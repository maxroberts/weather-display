# Plan

Staged, one stage at a time, with a review after each. Approach: bespoke, no Grafana
(user's choice, 2026-11-30). The Pi queries InfluxDB itself and draws the screen with
Pillow. See [os_and_display_approach.md](os_and_display_approach.md).

1. **Repo and OS (done 2026-11-30).** Repo scaffold; OS choice; the Pi's
   deployable config (`hardware/display_pi`) with key-only SSH and manual upgrades.
   Done when the Pi is flashed, deployed, upgraded once, and reachable as
   `rpi-weather-display`.
2. **Pixels on the screen (next).** The screen is HDMI and appears as `/dev/fb0` (16 bpp). It
   reports no EDID, so force its native resolution on the kernel command line
   (`video=HDMI-A-1:...`); hide the console cursor and turn off blanking (kernel
   command line, from `provision.sh`), and show a test image drawn with Pillow from a
   systemd service.
3. **Current weather.** Query InfluxDB's HTTP API (stdlib only) for the latest readings
   and draw them, with large numbers sized for 5 inches, the reading time, and a
   stale-data indicator. Redraw every minute. InfluxDB 1.12.3 (InfluxQL) on dax-mini,
   database `homeassistant`, with a read-only user for the display. Still to find: the
   Ambient Weather and AirGradient measurements and fields to show.
