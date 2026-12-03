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
      - the shell scripts pass `bash -n` (syntax);
      - the files that run on the Pi are executable in the repo, since provision.sh
        sets modes by path but deploy rsyncs with -a;
      - every file under rootfs/ says it is deployed from this repo (the README's
        promise, so nobody edits it on the Pi).
"""

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PI = ROOT / "hardware/display_pi"
UPGRADE_CMD = PI / "rootfs/usr/local/sbin/weather-display-os-upgrade"
SHELL_SCRIPTS = [
    PI / "provision.sh",
    UPGRADE_CMD,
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
