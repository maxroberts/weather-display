"""weather-display: show current weather readings on a Raspberry Pi 1 B+ with a 5-inch screen.

Summary:
    The package that runs on the display Pi as weather-display.service
    (`python3 -m weather_display`): every minute it fetches the latest weather readings
    from InfluxDB and draws them on the HDMI screen.

Details:
    Modules, in the order a redraw uses them:
      __main__      the once-a-minute loop and command-line options;
      influx        InfluxDB 1.x client (InfluxQL over HTTP, stdlib only) and settings;
      weather       fetches the station and AirGradient readings and draws the screen,
                    greying out a source that has gone quiet;
      fonts         DejaVu Sans (Pillow's font where it isn't installed);
      framebuffer   writes Pillow images to /dev/fb0 (RGB565 on the Pi);
      test_pattern  stage 2's screen check (--test-pattern).
    No Grafana, desktop or browser is involved. On the Pi it runs on the system python3
    with apt packages (python3-pil), not under uv, since ARMv6 wheels would have to be
    compiled on the Pi. So it must stay stdlib + Pillow only.
"""
