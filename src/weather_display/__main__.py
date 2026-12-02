"""Entry point: redraw the screen once a minute (`python3 -m weather_display`).

Summary:
    What the Pi's weather-display.service runs (hardware/display_pi/rootfs/etc/systemd/
    system/weather-display.service): every minute it fetches the latest readings from
    InfluxDB and shows the weather screen.

Details:
    Each redraw reads the framebuffer's live geometry (framebuffer.read_info), fetches the
    readings (weather.fetch, via influx), draws them at that size (weather.draw) and
    writes the image (framebuffer.show). The colours follow the sun: light mode between
    sunrise and sunset, dark mode otherwise (weather.theme_for). The sunrise and sunset
    times come from Home Assistant through InfluxDB (weather.fetch_sun), fetched at the
    first redraw and then hourly (SUN_REFRESH; after a failed fetch, again at the next
    redraw), and kept between redraws, so a failed fetch leaves the last known times in
    use; until the first success the screen is dark. STATUS also shows the days since the Pi's
    last OS upgrade (weather.read_pi_status, from the upgrade stamp). If the fetch fails
    (no network, InfluxDB down, bad login, missing settings), the screen shows "No
    weather data" and the error rather than old numbers, and the traceback goes to stdout
    (the journal). Then it sleeps until just after the next whole minute, so the clock
    on screen (12-hour, AM/PM) is right. A failure to draw or write is logged and
    retried at the next minute rather than ending the service.

    InfluxDB settings come from the INFLUX_* environment variables (systemd loads them on
    the Pi from /etc/weather-display/env), or from a file given with --env-file (e.g.
    .env on the Mac). The password is never printed.

    Options:
      --once           draw one frame and exit; errors in drawing or writing are raised
                       (a failed fetch still draws the "No weather data" screen). For
                       checking by hand; the tests use it.
      --test-pattern   show stage 2's test pattern (test_pattern.draw) instead of the
                       weather; needs no InfluxDB.
      --env-file PATH  read the INFLUX_* settings from PATH instead of the environment.
      --device, --sysfs  framebuffer device and its sysfs folder (defaults /dev/fb0 and
                       /sys/class/graphics/fb0), for testing against plain files.
"""

import argparse
import time
import traceback
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from . import framebuffer, influx, test_pattern, weather

SUN_REFRESH = 3600  # seconds between fetches of the sunrise and sunset times


@dataclass
class Sun:
    """The sun times kept between redraws: the last fetched (None until one succeeds) and when."""

    times: weather.SunTimes | None = None
    fetched: float = 0.0

    def update(self, config: influx.Config, now: float) -> None:
        """Fetch the times if none are known or they're SUN_REFRESH old; on failure keep the old ones.

        A failure is logged (traceback to the journal) and retried at the next redraw.
        """
        if self.times is not None and now - self.fetched < SUN_REFRESH:
            return
        try:
            self.times, self.fetched = weather.fetch_sun(config), now
        except Exception:  # no connection, InfluxDB error, missing or bad sun entity
            traceback.print_exc()


def picture(size: tuple[int, int], args: argparse.Namespace, sun: Sun):
    """Make the image to show: the test pattern, or the weather (or its error screen).

    Also refreshes `sun` when due, and draws in the theme it gives for now.
    """
    now = datetime.now()
    if args.test_pattern:
        return test_pattern.draw(size, now)
    try:
        config = influx.Config.from_env_file(args.env_file) if args.env_file else influx.Config.from_env()
    except KeyError as e:  # a missing INFLUX_* setting
        traceback.print_exc()
        config, snapshot, error = None, None, f"setting {e} missing"
    if config is not None:
        try:
            snapshot, error = weather.fetch(config), ""
        except Exception as e:  # no connection, HTTP error, InfluxDB error
            traceback.print_exc()
            snapshot, error = None, f"{type(e).__name__}: {e}"
        sun.update(config, now.timestamp())
    theme = weather.theme_for(sun.times, now.timestamp())
    return weather.draw(size, snapshot, now, error, weather.read_pi_status(), theme)


def redraw(args: argparse.Namespace, sun: Sun) -> None:
    """Draw one frame at the framebuffer's current size and put it on screen."""
    info = framebuffer.read_info(args.sysfs)
    framebuffer.show(picture((info.width, info.height), args, sun), args.device, info)


def main(argv: list[str] | None = None) -> None:
    """Parse the options, then redraw once (--once) or every minute forever."""
    parser = argparse.ArgumentParser(prog="weather_display", description=__doc__.splitlines()[0])
    parser.add_argument("--once", action="store_true", help="draw one frame and exit")
    parser.add_argument("--test-pattern", action="store_true", help="show the test pattern")
    parser.add_argument("--env-file", type=Path, help="read INFLUX_* settings from this file")
    parser.add_argument("--device", type=Path, default=framebuffer.DEVICE)
    parser.add_argument("--sysfs", type=Path, default=framebuffer.SYSFS)
    args = parser.parse_args(argv)
    sun = Sun()
    if args.once:
        redraw(args, sun)
        return
    print("weather-display: redrawing every minute", flush=True)
    while True:
        try:
            redraw(args, sun)
        except Exception:  # keep the service alive; the journal gets the traceback
            traceback.print_exc()
        time.sleep(60 - time.time() % 60 + 0.5)  # just after the next whole minute


if __name__ == "__main__":
    main()
