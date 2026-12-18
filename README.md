# weather-display

A current-weather display on an old Raspberry Pi 1 Model B+ with a 5-inch 800×480 HDMI screen (ELECROW). It shows
the latest readings from the weather data in InfluxDB on the local network, and does
nothing else.

**Status (2026-11-30):** stage 3 of [documentation/PLAN.md](documentation/PLAN.md) is on the
Pi, awaiting review: it shows the current Ambient Weather station and AirGradient readings
from InfluxDB, redrawn every minute. Known issue: the Pi's Wi-Fi link is erratic (see
[hardware/display_pi/README.md](hardware/display_pi/README.md), "Not done yet").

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
The InfluxDB login goes in `.env` (gitignored; copy `.env.example`). The deploy sends it
to the Pi.
```sh
scripts/deploy_display_pi.sh [--base-only] [host]   # push config + code and provision (sudo password prompt)
scripts/upgrade_pi.sh [host]          # OS upgrade now, no password (the Pi also upgrades itself nightly at midnight)
ssh rpi-weather-display              # login shows "N days since the last OS upgrade"
```
`host` defaults to `rpi-weather-display`, the alias for the Pi in the Mac's `~/.ssh/config`.
On the Pi, `python3 -m weather_display --once --test-pattern` (as root, in
`/opt/weather-display`) shows stage 2's test pattern until the service's next redraw.

## Codebase architecture
- **`hardware/display_pi/`**: the Pi's setup. `provision.sh` runs on the Pi as root and
  installs `rootfs/` over `/`. The overlay holds key-only SSH, a nightly OS upgrade at
  midnight (a systemd timer; apt's own random-time upgrades are off), a passwordless
  sudo rule for the one upgrade command, an upgrade-age login reminder,
  zram-only swap, a LAN-only firewall (nftables; web access only during the nightly
  upgrade), a persistent journal (200 MB), and a Wi-Fi watchdog that reconnects,
  power-cycles the USB dongle, then restarts the Pi while the router stays unreachable. It also masks services and drivers a display-only Pi 1 doesn't
  need (including avahi, so `.local` names don't resolve). Details: [hardware/display_pi/README.md](hardware/display_pi/README.md).
- **`scripts/`** (run on the Mac):
  - `deploy_display_pi.sh` copies `hardware/display_pi`, the code and `.env` to the
    Pi and runs `provision.sh` with sudo, which installs `.env` as the root-only
    `/etc/weather-display/env` that the service loads.
  - `upgrade_pi.sh` runs `weather-display-os-upgrade` on the Pi over SSH.
  - `make_screen_images.py` makes the screen's two corner pictures
    (`src/weather_display/images/`) from the transparent cut-outs in `assets/`: cropped
    and scaled to 110 px high, keeping the transparency (the Pi puts them on the
    mode's background). Rerun it after changing an original.
- **`src/weather_display/`**: the display software, run on the Pi by
  `weather-display.service` as `python3 -m weather_display`, under its own no-login
  user `weather-display` with systemd hardening (system python3 with apt's
  Pillow, not uv: ARMv6 wheels would have to be compiled on the Pi; so stdlib + Pillow
  only). The deploy copies it to `/opt/weather-display`. Once a minute `__main__`:
  1. `weather.fetch` asks InfluxDB (via `influx.latest`, one InfluxQL query over HTTP)
     for the newest value of each `ripleys_weather_station_*` (Ambient Weather) and
     `o_1pst_*` (AirGradient) sensor. Home Assistant's schema: one measurement per
     unit, the sensor in the `entity_id` tag, the number in `value`. Hourly,
     `weather.fetch_sun` also reads Home Assistant's next sunrise and sunset
     (`sensor.sun_next_rising`/`_setting`, via `influx.latest_text`), and
     `weather.theme_for` picks the colours: light mode (Grafana's light theme on white)
     between sunrise and sunset, dark mode (the original, on black) otherwise; stale
     times roll on by whole days, and with none the screen stays dark.
  2. `weather.draw` lays out the 800×480 screen: temperature, wind, pressure, rain,
     sun, an AQI from PM2.5, and CO₂; times in 12-hour AM/PM. Temperature, UV and AQI
     are coloured by the thresholds of the user's Grafana dashboard "Cynthia Ave Air
     Quality", and the AQI uses that dashboard's formula. Home Assistant writes only
     on change, so each source is judged by its newest reading of any kind; after 15
     min of silence its numbers go grey and its "last update" line says since when.
     Below a thin line, two panels: AIR (AQI, CO₂) and STATUS (each source's last
     update, the days since the Pi's last OS upgrade, and "reboot needed"), then two
     small pictures in the bottom-right corner (robots, then a 40 nearest the edge),
     as far from the side edge as from the bottom. If the fetch fails, the screen shows
     "No weather data" and the error instead of numbers.
  3. `framebuffer.show` writes the image to `/dev/fb0` (RGB565, packed with Pillow's
     C code), turned 180° because the screen is mounted upside down (`UPSIDE_DOWN`;
     the kernel's boot text still shows upside down).
  On the Pi 1 this takes about 1.3 s (fetch 0.8, draw 0.3, encode 0.2), plus 3 s of
  imports at service start. `fonts` loads DejaVu Sans; `test_pattern` is stage 2's
  screen check.
- **`tests/`**: a smoke test, the framebuffer encoding and a test-pattern redraw against
  fake files (`test_framebuffer.py`), the InfluxDB client and weather screen against a
  fake InfluxDB server (`test_weather.py`), and checks of the Pi config that can run on the Mac
  (`test_display_pi_config.py`).
- **`documentation/datasheets/`**: local copies of the hardware makers' documentation,
  a link to the screen's CAD model (Onshape), and notes on what holds for our units (the Elecrow 5-inch screen, Rev3.0: powered
  through the GPIO header, manual backlight switch only).
- **Key decisions** ([documentation/os_and_display_approach.md](documentation/os_and_display_approach.md)):
  - 32-bit Pi OS Lite Trixie, no desktop.
  - Bespoke display, no Grafana: the Pi queries InfluxDB's HTTP API itself and draws
    the readings with Pillow straight to the HDMI screen's framebuffer (`/dev/fb0`).
    Grafana has had no 32-bit ARM builds since 2023, and ARMv6 browsers are
    unreliable.
  - The SSH and upgrade setup follows the user's roboscope repo.
