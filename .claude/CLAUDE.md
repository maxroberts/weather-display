# weather-display

Current-weather display on a Raspberry Pi 1 Model B+ (BCM2835, ARMv6, single core) with a
~5-inch screen, showing the latest readings from InfluxDB on the LAN. Nothing else runs
on it. Plan: `documentation/PLAN.md`; OS and approach: `documentation/os_and_display_approach.md`.

## Hardware
- Pi: `max@weather-display.local`, Raspberry Pi OS Lite 32-bit Trixie, SSH keys only.
  Config lives in `hardware/display_pi/` and is applied with `scripts/deploy_display_pi.sh`.
  Change config there, never only on the Pi. sudo needs the user's password; never write
  it into a file (scripts use `ssh -t` or `sudo -S -p ""`).
- Screen: 5-inch HDMI, so the framebuffer is `/dev/fb0` (size and pixel format to be
  checked on the Pi). Being flashed 2026-11-30.

## Commands
- `uv sync --dev`: install; `uv run pytest`: tests.
- `scripts/deploy_display_pi.sh [host]`: rsync `hardware/display_pi` and run its
  idempotent `provision.sh` (sudo password prompt).
- `scripts/upgrade_pi.sh [host]`: OS upgrade, no password (a sudoers rule allows
  `/usr/local/sbin/weather-display-os-upgrade` only). Automatic upgrades are off.

## Conventions
- Modelled on the user's roboscope repo (`/Volumes/BackUp_T7/Dropbox/Telescope/roboscope`,
  `hardware/camera_pi` is the same chip and OS). Reuse its patterns for Pi setup.
- Code that runs on the Pi uses the system python3 + apt packages (python3-pil), not uv:
  stdlib + Pillow only. Bespoke display (user's choice, 2026-11-30): query InfluxDB
  directly, draw with Pillow to `/dev/fb0`. No Grafana, desktop or browser.
- Every file under `rootfs/` says it is deployed from this repo.
