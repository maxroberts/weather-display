"""Entry point: redraw the screen once a minute (`python3 -m weather_display`).

Summary:
    What the Pi's weather-display.service runs (hardware/display_pi/rootfs/etc/systemd/
    system/weather-display.service): every minute it fetches the latest readings from
    InfluxDB and shows the weather screen.

Details:
    Each redraw reads the framebuffer's live geometry (framebuffer.read_info), fetches the
    readings (weather.fetch, via influx), draws them at that size (weather.draw) and
    writes the image (framebuffer.show). The footer also shows the days since the Pi's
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
from datetime import datetime
from pathlib import Path

from . import framebuffer, influx, test_pattern, weather


def picture(size: tuple[int, int], args: argparse.Namespace):
    """Make the image to show: the test pattern, or the weather (or its error screen)."""
    now = datetime.now()
    if args.test_pattern:
        return test_pattern.draw(size, now)
    try:
        config = influx.Config.from_env_file(args.env_file) if args.env_file else influx.Config.from_env()
        snapshot, error = weather.fetch(config), ""
    except KeyError as e:  # a missing INFLUX_* setting
        traceback.print_exc()
        snapshot, error = None, f"setting {e} missing"
    except Exception as e:  # no connection, HTTP error, InfluxDB error
        traceback.print_exc()
        snapshot, error = None, f"{type(e).__name__}: {e}"
    return weather.draw(size, snapshot, now, error, weather.read_pi_status())


def redraw(args: argparse.Namespace) -> None:
    """Draw one frame at the framebuffer's current size and put it on screen."""
    info = framebuffer.read_info(args.sysfs)
    framebuffer.show(picture((info.width, info.height), args), args.device, info)


def main(argv: list[str] | None = None) -> None:
    """Parse the options, then redraw once (--once) or every minute forever."""
    parser = argparse.ArgumentParser(prog="weather_display", description=__doc__.splitlines()[0])
    parser.add_argument("--once", action="store_true", help="draw one frame and exit")
    parser.add_argument("--test-pattern", action="store_true", help="show the test pattern")
    parser.add_argument("--env-file", type=Path, help="read INFLUX_* settings from this file")
    parser.add_argument("--device", type=Path, default=framebuffer.DEVICE)
    parser.add_argument("--sysfs", type=Path, default=framebuffer.SYSFS)
    args = parser.parse_args(argv)
    if args.once:
        redraw(args)
        return
    print("weather-display: redrawing every minute", flush=True)
    while True:
        try:
            redraw(args)
        except Exception:  # keep the service alive; the journal gets the traceback
            traceback.print_exc()
        time.sleep(60 - time.time() % 60 + 0.5)  # just after the next whole minute


if __name__ == "__main__":
    main()
