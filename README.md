# weather-display

A current-weather display on an old Raspberry Pi 1 Model B+ with a 5-inch HDMI screen. It shows
the latest readings from the weather data in InfluxDB on the local network, and does
nothing else.

**Status (2026-11-30):** stage 1 of [documentation/PLAN.md](documentation/PLAN.md) is done:
the Pi is provisioned and upgraded, and the read-only InfluxDB login works. There's no
display code yet (stage 2).

## Prerequisites
- [uv](https://docs.astral.sh/uv/) on the Mac.
- A Raspberry Pi 1 B+ flashed with Raspberry Pi OS Lite (32-bit) as described in
  [documentation/os_and_display_approach.md](documentation/os_and_display_approach.md),
  with the Mac's SSH key, and an `rpi-weather-display` entry in the Mac's `~/.ssh/config`.

## Setup
```sh
uv sync --dev
uv run pytest
```

## Usage
```sh
scripts/deploy_display_pi.sh [host]   # push hardware/display_pi config and provision (sudo password prompt)
scripts/upgrade_pi.sh [host]          # OS upgrade on the Pi, no password (automatic upgrades are off)
ssh rpi-weather-display              # login shows "N days since the last OS upgrade"
```
`host` defaults to `rpi-weather-display`, the alias for the Pi in the Mac's `~/.ssh/config`.

## Codebase architecture
- **`hardware/display_pi/`**: the Pi's setup. `provision.sh` runs on the Pi as root and
  installs `rootfs/` over `/`. The overlay holds key-only SSH, automatic upgrades off,
  a passwordless sudo rule for the one upgrade command, an upgrade-age login reminder,
  and zram-only swap. Details: [hardware/display_pi/README.md](hardware/display_pi/README.md).
- **`scripts/`** (run on the Mac):
  - `deploy_display_pi.sh` rsyncs `hardware/display_pi` to the Pi and runs
    `provision.sh` with sudo.
  - `upgrade_pi.sh` runs `weather-display-os-upgrade` on the Pi over SSH.
- **`src/weather_display/`**: the display software, still empty. On the Pi it will run
  on the system python3 with apt's Pillow, not under uv, because ARMv6 wheels would have
  to be compiled on the Pi. Keep it stdlib + Pillow only.
- **`tests/`**: a smoke test, and checks of the Pi config that can run on the Mac
  (`test_display_pi_config.py`).
- **Key decisions** ([documentation/os_and_display_approach.md](documentation/os_and_display_approach.md)):
  - 32-bit Pi OS Lite Trixie, no desktop.
  - Bespoke display, no Grafana: the Pi queries InfluxDB's HTTP API itself and draws
    the readings with Pillow straight to the HDMI screen's framebuffer (`/dev/fb0`).
    Grafana has had no 32-bit ARM builds since 2023, and ARMv6 browsers are
    unreliable.
  - The SSH and upgrade setup follows the user's roboscope repo.
