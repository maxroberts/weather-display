# Plan

Staged, one stage at a time, with a review after each. Approach: bespoke, no Grafana
(user's choice, 2026-11-30). The Pi queries InfluxDB itself and draws the screen with
Pillow. See [os_and_display_approach.md](os_and_display_approach.md).

1. **Repo and OS (done 2026-11-30).** Repo scaffold; OS choice; the Pi's
   deployable config (`hardware/display_pi`) with key-only SSH and on-demand upgrades
   (nightly since stage 3).
   Done when the Pi is flashed, deployed, upgraded once, and reachable as
   `rpi-weather-display`.
2. **Pixels on the screen (done 2026-11-30: border on all four sides, colours correct, "drawn" time matched the photo's 14:47 timestamp).** The screen is HDMI and appears as `/dev/fb0` (16 bpp). It
   is an ELECROW 5-inch, 800x480, whose EDID is invalid, so force 800x480 on the kernel
   command line (`video=HDMI-A-1:...`); hide the console cursor and turn off blanking (kernel
   command line, from `provision.sh`), and show a test image drawn with Pillow from a
   systemd service.
3. **Current weather (on the Pi 2026-11-30; awaiting review).** Query InfluxDB's HTTP
   API (stdlib only) for the latest readings and draw them, with large numbers sized for
   5 inches, the reading time, and a stale-data indicator. Redraw every minute.
   InfluxDB 1.12.3 (InfluxQL) on dax-mini, database `homeassistant`, read-only user
   `weather_display`. Sensors: `ripleys_weather_station_*` (Ambient Weather) and
   `o_1pst_*` (AirGradient Open Air), in Home Assistant's one-measurement-per-unit
   schema. Shown: temperature, feels-like, dew point, humidity, wind (speed, direction,
   gust), pressure, rain today and its rate, UV and irradiance, AQI (from PM2.5) and
   CO2. First review (2026-11-30): temperature, UV and AQI coloured and the AQI
   computed as in the user's Grafana dashboard; "last update" lines and days since the
   last OS upgrade; 12-hour AM/PM times; OS upgrades nightly at midnight. Then
   (2026-12-01): two pictures in the bottom-right corner, and the bottom split into AIR
   and STATUS panels; light mode between sunrise and sunset and dark mode otherwise,
   from Home Assistant's sun times (always on, no night blanking: the user's choice).
   Other readings exist (indoor temperature and humidity, monthly
   rain, PM1/PM10, VOC and NOx indices).
