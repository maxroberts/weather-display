"""Tests of the display Pi's deployable config (hardware/display_pi/).

Details:
    The config only runs on the Pi, so these check what can be checked on the Mac:
      - apt's own automatic update and upgrade are off (20auto-upgrades), and our
        nightly timer runs weather-display-os-upgrade at midnight instead;
      - upgrade-age.py prints the days since the upgrade stamp, with a WARNING past 3
        days or when no upgrade is recorded (run as a subprocess, with the stamp path
        overridden by WEATHER_DISPLAY_UPGRADE_STAMP);
      - weather-display-os-upgrade refuses any argument but `run` (exit 64), and refuses
        to run as non-root (exit 1), and touches the stamp only after an update in which
        every download succeeded (--error-on=any). Its real work is checked on the Pi;
      - kernel messages below alert level stay off the screen (the sysctl file sets the
        console level to 2, sorts after Pi OS's 98-rpi.conf, and provision.sh applies it);
      - the journal is kept on disk (a journald drop-in that sorts after Pi OS's
        RAM-only 40-rpi-volatile-storage.conf), and provision.sh restarts journald;
      - the Wi-Fi watchdog (run with stub ip/ping/nmcli/systemctl/sleep and a fake clock
        and paths): quiet while the router answers; after 3 min down it reconnects, after
        8 min power-cycles the USB ports, after 15 min restarts the Pi, once each; no
        second restart within 6 h (it starts the steps over instead); logs the recovery;
        does nothing while Ethernet is connected; and its timer runs every minute;
      - the firewall (nftables.conf): drops by default in, out and forward; lets in only
        the LAN (plus replies, DHCP replies and IPv6 neighbor messages); lets out only
        the LAN, DHCP and NTP, with no web access outside the maintenance chain, which is
        empty; the OS upgrade opens and closes web access there; provision.sh checks
        the rules and schedules the rollback before loading them, and the deploy
        confirms over a new SSH connection;
      - the display service runs as the no-login user weather-display (created by
        provision.sh) with the hardening settings, and without PrivateDevices;
      - the shell scripts pass `bash -n` (syntax);
      - the files that run on the Pi are executable in the repo, since provision.sh
        sets modes by path but deploy rsyncs with -a;
      - every file under rootfs/ says it is deployed from this repo (the README's
        promise, so nobody edits it on the Pi).
"""

import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PI = ROOT / "hardware/display_pi"
UPGRADE_CMD = PI / "rootfs/usr/local/sbin/weather-display-os-upgrade"
WATCHDOG_CMD = PI / "rootfs/usr/local/sbin/weather-display-wifi-watchdog"
SHELL_SCRIPTS = [
    PI / "provision.sh",
    UPGRADE_CMD,
    WATCHDOG_CMD,
    PI / "rootfs/etc/update-motd.d/95-weather-display-upgrade-age",
    ROOT / "scripts/deploy_display_pi.sh",
    ROOT / "scripts/upgrade_pi.sh",
]


def test_automatic_upgrades_are_off():
    """APT::Periodic turns off both the package-list update and the upgrade."""
    text = (PI / "rootfs/etc/apt/apt.conf.d/20auto-upgrades").read_text()
    assert 'Update-Package-Lists "0"' in text and 'Unattended-Upgrade "0"' in text


def test_nightly_upgrade_timer():
    """The timer fires at midnight daily and starts the service, which runs the upgrade command."""
    units = PI / "rootfs/etc/systemd/system"
    timer = (units / "weather-display-os-upgrade.timer").read_text()
    service = (units / "weather-display-os-upgrade.service").read_text()
    assert "\nOnCalendar=*-*-* 00:00:00\n" in timer and "WantedBy=timers.target" in timer
    assert "\nExecStart=/usr/local/sbin/weather-display-os-upgrade run\n" in service
    assert "enable --now weather-display-os-upgrade.timer" in (PI / "provision.sh").read_text()


def test_kernel_messages_stay_off_screen():
    """Console log level 2: the critical "Undervoltage detected!" isn't drawn over the display."""
    conf = PI / "rootfs/etc/sysctl.d/99-weather-display-console.conf"
    assert "\nkernel.printk = 2 4 1 3\n" in conf.read_text()
    assert "sysctl -q -p /etc/sysctl.d/99-weather-display-console.conf" in (PI / "provision.sh").read_text()
    # systemd-sysctl applies files in name order; Pi OS's 98-rpi.conf sets printk 3.
    assert conf.name > "98-rpi.conf"


def test_journal_is_persistent():
    """The journal survives restarts: Storage=persistent, applied after Pi OS's volatile default."""
    conf = PI / "rootfs/etc/systemd/journald.conf.d/90-weather-display-persistent.conf"
    text = conf.read_text()
    assert "\n[Journal]\nStorage=persistent\n" in text and "\nSystemMaxUse=" in text
    # journald applies drop-ins in name order; Pi OS's 40-rpi-volatile-storage.conf sets volatile.
    assert conf.name > "40-rpi-volatile-storage.conf"
    assert "systemctl restart systemd-journald" in (PI / "provision.sh").read_text()


class Watchdog:
    """Runs weather-display-wifi-watchdog on the Mac against stub commands and fake files.

    Stubs on PATH: `ip` prints a default route via 192.168.0.1 (unless `route` is False),
    `ping` succeeds if `router_up`, and nmcli/systemctl/sleep only record their arguments
    in calls.log. `run(minute)` runs one check at that many minutes past a fixed start
    and returns its output.
    """

    def __init__(self, tmp_path: Path):
        self.dir = tmp_path
        self.bin = tmp_path / "bin"
        self.bin.mkdir()
        self.calls = tmp_path / "calls.log"
        self.usb = tmp_path / "usb-disable"
        self.usb.write_text("0\n")
        self.eth = tmp_path / "eth-carrier"
        self.eth.write_text("0\n")
        self.router_up, self.route = True, True
        for name in ("nmcli", "systemctl", "sleep"):
            self.stub(name, f'echo "{name} $*" >> "{self.calls}"')

    def stub(self, name: str, body: str) -> None:
        path = self.bin / name
        path.write_text(f"#!/bin/bash\n{body}\n")
        path.chmod(0o755)

    def run(self, minute: int) -> str:
        self.stub("ip", 'echo "default via 192.168.0.1 dev wlan0 proto static metric 600"'
                  if self.route else "true")
        self.stub("ping", "exit 0" if self.router_up else "exit 1")
        env = {"PATH": f"{self.bin}:/usr/bin:/bin", "WATCHDOG_NOW": str(1_000_000 + 60 * minute),
               "WATCHDOG_STATE": str(self.dir / "state"),
               "WATCHDOG_REBOOT_STAMP": str(self.dir / "lib/last-reboot"),
               "WATCHDOG_USB_GANG_POWER": str(self.usb), "WATCHDOG_ETH_CARRIER": str(self.eth)}
        return subprocess.run(["bash", str(WATCHDOG_CMD)], capture_output=True, text=True,
                              timeout=20, env=env, check=True).stdout

    def called(self) -> list[str]:
        return self.calls.read_text().splitlines() if self.calls.exists() else []


def test_watchdog_quiet_while_router_answers(tmp_path):
    """Router answers: no output, no actions, no state."""
    w = Watchdog(tmp_path)
    assert w.run(0) == "" and w.called() == [] and not (tmp_path / "state").exists()


def test_watchdog_escalates_once_per_step(tmp_path):
    """Down from minute 0 (no route, as when NetworkManager gave up): reconnect at 3 min,
    USB power-cycle at 8, restart at 15, each once; the USB switch ends back on."""
    w = Watchdog(tmp_path)
    w.router_up, w.route = False, False
    outputs = {m: w.run(m) for m in range(0, 20)}
    assert "Wi-Fi down: no reply from the router (no default route on wlan0)" in outputs[0]
    assert w.called() == ["nmcli device connect wlan0", "sleep 5", "systemctl reboot"]
    assert "reconnect" in outputs[3] and "power-cycling" in outputs[8] and "restarting" in outputs[15]
    assert all(outputs[m] == "" for m in (1, 2, 4, 7, 9, 14, 16, 19))
    assert w.usb.read_text().strip() == "0"
    assert (tmp_path / "lib/last-reboot").read_text().strip() == str(1_000_000 + 15 * 60)


def test_watchdog_no_second_restart_within_6_hours(tmp_path):
    """After a watchdog restart, another outage reconnects and power-cycles again but
    doesn't restart until 6 h have passed; it starts the steps over instead."""
    w = Watchdog(tmp_path)
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib/last-reboot").write_text(f"{1_000_000}\n")  # a restart at minute 0
    w.router_up = False
    outputs = {m: w.run(m) for m in range(60, 76)}
    assert "starting the steps over" in outputs[75]
    assert w.called() == ["nmcli device connect wlan0", "sleep 5"]
    w.run(78)  # 3 min after starting over: reconnect again
    assert w.called()[-1] == "nmcli device connect wlan0"
    outputs = {m: w.run(m) for m in range(361, 380)}  # past 6 h
    assert "systemctl reboot" in w.called()


def test_watchdog_logs_recovery(tmp_path):
    """When the router answers again, it says how long Wi-Fi was down and clears its state."""
    w = Watchdog(tmp_path)
    w.router_up = False
    w.run(0)
    w.run(4)
    w.router_up = True
    assert w.run(5) == "Wi-Fi back: router 192.168.0.1 answers after 5 min down\n"
    assert not (tmp_path / "state").exists()


def test_watchdog_idle_with_ethernet(tmp_path):
    """With an Ethernet cable connected it does nothing, even if Wi-Fi is down."""
    w = Watchdog(tmp_path)
    w.eth.write_text("1\n")
    w.router_up = False
    assert all(w.run(m) == "" for m in range(0, 30)) and w.called() == []


def test_watchdog_timer_every_minute():
    """The timer runs the check every minute from 3 min after boot; provision.sh enables it."""
    units = PI / "rootfs/etc/systemd/system"
    timer = (units / "weather-display-wifi-watchdog.timer").read_text()
    service = (units / "weather-display-wifi-watchdog.service").read_text()
    assert "\nOnBootSec=3min\n" in timer and "\nOnUnitActiveSec=1min\n" in timer
    assert "\nExecStart=/usr/local/sbin/weather-display-wifi-watchdog\n" in service
    assert "enable --now weather-display-wifi-watchdog.timer" in (PI / "provision.sh").read_text()


NFT = PI / "rootfs/etc/nftables.conf"


def nft_chain(name: str) -> list[str]:
    """The rule lines of one chain in nftables.conf, without blanks and comments."""
    text = NFT.read_text()
    body = re.search(r"\n\tchain " + name + r" \{\n(.*?)\t\}", text, re.S).group(1)
    return [l.strip() for l in body.splitlines() if l.strip() and not l.strip().startswith("#")]


def test_firewall_drops_by_default():
    """Input, forward and output all default to drop; only the LAN is defined as trusted."""
    for chain in ("input", "forward", "output"):
        assert "policy drop;" in nft_chain(chain)[0]
    assert "\ndefine LAN4 = 192.168.0.0/24\n" in NFT.read_text()
    assert NFT.read_text().count("flush ruleset") == 1


def test_firewall_incoming_lan_only():
    """Incoming: the LAN, replies, private/link-local IPv6, neighbor messages, DHCP replies."""
    rules = nft_chain("input")
    assert "ip saddr $LAN4 accept" in rules
    assert "ct state established,related accept" in rules
    assert "udp sport 67 udp dport 68 accept" in rules
    accepts = [r for r in rules if r.endswith("accept")]
    # No rule accepts by port alone (which would admit the internet).
    assert not [r for r in accepts if r.startswith(("tcp dport", "udp dport"))]


def test_firewall_outgoing_lan_dhcp_ntp_only():
    """Outgoing: the LAN, DHCP, NTP; web access only via the (empty) maintenance chain."""
    rules = nft_chain("output")
    assert "ip daddr { $LAN4, 255.255.255.255 } accept" in rules
    port_rules = [r for r in rules if "dport" in r]
    assert port_rules == ["udp dport 67 accept", "udp dport 123 accept"]
    assert "jump maintenance" in rules
    assert rules[-2].startswith("limit rate 6/minute log prefix")
    assert nft_chain("maintenance") == []


def test_upgrade_opens_web_access_for_its_run_only():
    """The OS upgrade adds TCP 80/443 to the maintenance chain and empties it on exit."""
    text = UPGRADE_CMD.read_text()
    add = text.index("nft add rule inet weather_display maintenance tcp dport '{ 80, 443 }' accept")
    trap = text.index("trap 'nft flush chain inet weather_display maintenance' EXIT")
    apt = text.index("apt-get -o DPkg::Lock::Timeout=900 -q --error-on=any update")
    assert add < trap < apt


def test_firewall_loaded_with_rollback_and_confirmed():
    """provision.sh checks the rules, schedules the rollback, then loads; deploy confirms."""
    text = (PI / "provision.sh").read_text()
    check = text.index("nft -c -f /etc/nftables.conf")
    rollback = text.index("systemd-run --quiet --on-active=180 --unit=weather-display-fw-rollback")
    load = text.index("nft -f /etc/nftables.conf")
    assert check < rollback < load
    assert "systemctl enable nftables.service" in text
    deploy = (ROOT / "scripts/deploy_display_pi.sh").read_text()
    assert 'touch "/tmp/weather-display-fw-ok-$(cat /run/weather-display-fw-nonce)"' in deploy


def test_display_service_unprivileged_and_hardened():
    """weather-display.service: its own no-login user, video group, hardening on, /dev kept."""
    unit = (PI / "rootfs/etc/systemd/system/weather-display.service").read_text()
    lines = set(unit.splitlines())
    assert {"User=weather-display", "Group=weather-display", "SupplementaryGroups=video"} <= lines
    assert {"ProtectSystem=strict", "ProtectHome=yes", "PrivateTmp=yes", "NoNewPrivileges=yes",
            "CapabilityBoundingSet="} <= lines
    assert "PrivateDevices=yes" not in lines  # would hide /dev/fb0
    provision = (PI / "provision.sh").read_text()
    assert "--shell /usr/sbin/nologin weather-display" in provision
    assert "usermod -aG video weather-display" in provision
    assert provision.index("usermod -aG video weather-display") < provision.index(
        "systemctl restart weather-display.service")


def upgrade_age(stamp: Path) -> str:
    """Run upgrade-age.py against `stamp` and return its one line of output."""
    script = PI / "rootfs/usr/local/lib/weather-display/upgrade-age.py"
    out = subprocess.run([sys.executable, str(script)], capture_output=True, text=True,
                         timeout=20, env={"WEATHER_DISPLAY_UPGRADE_STAMP": str(stamp)},
                         check=True)
    return out.stdout.strip()


def test_upgrade_age_message(tmp_path):
    """No stamp warns; a recent stamp gives the days; an old one warns with the days."""
    stamp = tmp_path / "last-os-upgrade"
    assert upgrade_age(stamp).startswith("WARNING: no OS upgrade recorded")
    stamp.touch()
    now = time.time()
    os.utime(stamp, (now - 2 * 86400, now - 2 * 86400))
    assert upgrade_age(stamp).startswith("2 days since the last OS upgrade")
    os.utime(stamp, (now - 5 * 86400, now - 5 * 86400))
    assert upgrade_age(stamp).startswith("WARNING: 5 days")
    os.utime(stamp, (now - 45 * 86400, now - 45 * 86400))
    assert upgrade_age(stamp).startswith("WARNING: 45 days")


@pytest.mark.parametrize("args, code", [([], 64), (["start"], 64), (["run", "x"], 1), (["run"], 1)])
def test_upgrade_command_refuses(args, code):
    """Only `run` is accepted, and only as root (the tests don't run as root)."""
    if os.geteuid() == 0:
        pytest.skip("running as root")
    rc = subprocess.run(["bash", str(UPGRADE_CMD), *args], capture_output=True,
                        timeout=20).returncode
    assert rc == code


def test_upgrade_stamp_needs_complete_index_download():
    """apt-get update runs with --error-on=any, so a failed download fails the run.

    Without it apt-get update exits 0 when the mirrors are unreachable (checked on the
    Pi, apt 3.0.4: 0 without, 100 with), and the stamp is touched after an upgrade that
    checked nothing (seen 2026-12-01). The stamp is touched only in the rc == 0 branch.
    """
    text = UPGRADE_CMD.read_text()
    assert "-q --error-on=any update && unattended-upgrade" in text
    assert text.index('if [ "$rc" -eq 0 ]; then') < text.index('touch "$STAMP"')


@pytest.mark.parametrize("script", SHELL_SCRIPTS, ids=lambda p: p.name)
def test_shell_scripts(script):
    """Each script parses, and is executable so rsync -a keeps the mode."""
    assert subprocess.run(["bash", "-n", str(script)], timeout=20).returncode == 0
    assert os.access(script, os.X_OK)


@pytest.mark.parametrize("path", sorted(p for p in (PI / "rootfs").rglob("*") if p.is_file()),
                         ids=lambda p: str(p.relative_to(PI / "rootfs")))
def test_rootfs_files_say_where_they_come_from(path):
    """Each deployed file carries the 'Deployed from the weather-display repo' note."""
    assert "Deployed from the weather-display repo" in path.read_text()
