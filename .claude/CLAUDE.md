# weather-display

Current-weather display on a Raspberry Pi 1 Model B+ (BCM2835, ARMv6, single core) with a
~5-inch screen, showing the latest readings from InfluxDB on the LAN. Nothing else runs
on it. Plan: `documentation/PLAN.md`; OS and approach: `documentation/os_and_display_approach.md`.

## Hardware
- Pi: ssh alias `rpi-weather-display` (192.168.0.158, user `max`, hostname
  `rpi-weather-display`), Pi OS Lite 32-bit Trixie (kernel 6.18 rpi-v6), on Wi-Fi
  (USB dongle), SSH keys only. Rebuilt on a new SD card 2026-11-30 (the first card
  failed; hardware/display_pi/README.md "SD card").
  Config lives in `hardware/display_pi/` and is applied with `scripts/deploy_display_pi.sh`.
  Change config there, never only on the Pi. sudo needs the Pi's password: it's in the
  Mac's Keychain as `weather-display-pi-sudo`, piped to `sudo -S -p ""` (`lan-sudo` skill);
  never print it or write it into a file.
- Screen: ELECROW 5-inch HDMI, 800x480 native, no touch panel (exact model unknown). Its EDID
  is invalid (all ff), so 800x480 is forced on the kernel command line. `/dev/fb0` is
  `vc4drmfb`, 800x480, 16 bpp (RGB565), stride 1600. weather-display.service draws it;
  the console login on tty1 is masked (SSH or the serial console to get in).
  Mounted upside down: framebuffer.show turns every frame 180° (UPSIDE_DOWN).
- Firewall (hardware/display_pi/rootfs/etc/nftables.conf, 2026-12-15): LAN only, in and
  out; the Pi can't reach the internet except while weather-display-os-upgrade runs.
  New outgoing needs (a service off the LAN) need a rule there.
- Trimmed for one core (hardware/display_pi/README.md): avahi is masked, so
  `.local` names don't resolve; use the ssh alias (IP).
- Data: InfluxDB 1.12.3 OSS (InfluxQL) at http://192.168.0.218:8086 on dax-mini,
  database `homeassistant` (Home Assistant's), auth on. Sources: an Ambient Weather
  station (`ripleys_weather_station_*`) and an AirGradient (`o_1pst_*`), Home Assistant
  schema: measurement = unit, `entity_id` tag, `value` field, written only on change.
  Credentials never go in the repo: `.env` (gitignored, see `.env.example`); the deploy
  installs it on the Pi as `/etc/weather-display/env` (root, 600). Don't print it.
- The Pi's Wi-Fi link was erratic on 2026-11-30: SSH transfers over ~60 KB stall
  (`scp` too). Keep transfers small; hardware/display_pi/README.md "Not done yet".

## Commands
- `uv sync --dev`: install; `uv run pytest`: tests.
- `scripts/deploy_display_pi.sh [--base-only] [host]`: pipe the sudo password from the
  Keychain (see Hardware): rsync `hardware/display_pi` and run its
  idempotent `provision.sh` (sudo password prompt).
- `scripts/upgrade_pi.sh [host]`: OS upgrade, no password (a sudoers rule allows
  `/usr/local/sbin/weather-display-os-upgrade` only). The Pi also runs it nightly at
  midnight (weather-display-os-upgrade.timer); apt's own automatic upgrades are off.

## Conventions
- Modelled on the user's roboscope repo (`/Volumes/BackUp_T7/Dropbox/Telescope/roboscope`,
  `hardware/camera_pi` is the same chip and OS). Reuse its patterns for Pi setup.
- Code that runs on the Pi uses the system python3 + apt packages (python3-pil), not uv:
  stdlib + Pillow only. Bespoke display (user's choice, 2026-11-30): query InfluxDB
  directly, draw with Pillow to `/dev/fb0`. No Grafana, desktop or browser.
- Every file under `rootfs/` says it is deployed from this repo.
