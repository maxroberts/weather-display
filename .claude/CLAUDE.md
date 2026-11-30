# weather-display

Current-weather display on a Raspberry Pi 1 Model B+ (BCM2835, ARMv6, single core) with a
~5-inch screen, showing the latest readings from InfluxDB on the LAN. Nothing else runs
on it. Plan: `documentation/PLAN.md`; OS and approach: `documentation/os_and_display_approach.md`.

## Hardware
- Pi: ssh alias `rpi-weather-display` (192.168.0.158, user `max`, hostname
  `rpi-weather-display`), Pi OS Lite 32-bit Trixie (kernel 6.18 rpi-v6), on Wi-Fi
  (USB dongle), SSH keys only. Provisioned and upgraded 2026-11-30.
  Config lives in `hardware/display_pi/` and is applied with `scripts/deploy_display_pi.sh`.
  Change config there, never only on the Pi. sudo needs the Pi's password: it's in the
  Mac's Keychain as `weather-display-pi-sudo`, piped to `sudo -S -p ""` (`lan-sudo` skill);
  never print it or write it into a file.
- Screen: 5-inch HDMI with no EDID, so KMS falls back to 1024x768. `/dev/fb0` is
  `vc4drmfb`, 16 bpp (RGB565), stride 2048 (2026-11-30). Native resolution still to
  be confirmed and forced.
- Data: InfluxDB 1.12.3 OSS (InfluxQL) at http://192.168.0.218:8086 on dax-mini,
  database `homeassistant` (Home Assistant's), auth on. Sources: an Ambient Weather
  station and an AirGradient. Credentials never go in the repo: see `.env.example`.

## Commands
- `uv sync --dev`: install; `uv run pytest`: tests.
- `scripts/deploy_display_pi.sh [host]` (the user runs it in their own terminal: sudo prompt): rsync `hardware/display_pi` and run its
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
