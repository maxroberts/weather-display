# Plan

Staged, one stage at a time, with a review after each. Approach: bespoke, no Grafana
(user's choice, 2026-11-30). The Pi queries InfluxDB itself and draws the screen with
Pillow. See [os_and_display_approach.md](os_and_display_approach.md).

1. **Repo and OS (this stage, 2026-11-30).** Repo scaffold; OS choice; the Pi's
   deployable config (`hardware/display_pi`) with key-only SSH and manual upgrades.
   Done when the Pi is flashed, deployed, upgraded once, and reachable as
   `weather-display.local`.
2. **Pixels on the screen.** The screen is HDMI, so it should appear as `/dev/fb0` with
   no driver setup. Check the framebuffer's size and pixel format
   (`/sys/class/graphics/fb0/`), hide the console cursor and turn off blanking (kernel
   command line, from `provision.sh`), and show a test image drawn with Pillow from a
   systemd service.
3. **Current weather.** Query InfluxDB's HTTP API (stdlib only) for the latest readings
   and draw them, with large numbers sized for 5 inches, the reading time, and a
   stale-data indicator. Redraw every minute. To find out first: where InfluxDB runs,
   its version (1.x InfluxQL or 2.x Flux), how it authenticates, and which measurements
   and fields to show.
