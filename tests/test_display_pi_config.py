"""Tests of the display Pi's deployable config (hardware/display_pi/).

Details:
    The config only runs on the Pi, so these check what can be checked on the Mac:
      - automatic apt update and upgrade are off (20auto-upgrades);
      - upgrade-age.py prints the days since the upgrade stamp, with a WARNING past 30
        days or when no upgrade is recorded (run as a subprocess, with the stamp path
        overridden by WEATHER_DISPLAY_UPGRADE_STAMP);
      - weather-display-os-upgrade refuses any argument but `run` (exit 64), and refuses
        to run as non-root (exit 1). Its real work is checked on the Pi;
      - the shell scripts pass `bash -n` (syntax);
      - the files that run on the Pi are executable in the repo, since provision.sh
        sets modes by path but deploy rsyncs with -a.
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
    os.utime(stamp, (now - 5 * 86400, now - 5 * 86400))
    assert upgrade_age(stamp).startswith("5 days since the last OS upgrade")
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


@pytest.mark.parametrize("script", SHELL_SCRIPTS, ids=lambda p: p.name)
def test_shell_scripts(script):
    """Each script parses, and is executable so rsync -a keeps the mode."""
    assert subprocess.run(["bash", "-n", str(script)], timeout=20).returncode == 0
    assert os.access(script, os.X_OK)
