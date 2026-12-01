"""The weather screen: fetch the current readings from InfluxDB and draw them for the 5-inch screen.

Summary:
    Stage 3's picture (documentation/PLAN.md). `fetch(config)` gets a Snapshot of the
    latest readings from the Ambient Weather station and the AirGradient (via
    weather_display.influx); `read_pi_status()` reads when the Pi's OS was last upgraded;
    `draw(size, snapshot, now, ...)` turns them into a Pillow image.
    weather_display.__main__ calls these every minute and shows the image with
    weather_display.framebuffer.

Details:
    Sensors (Home Assistant entity ids, found in the homeassistant database 2026-11-30):
      - STATION "ripleys_weather_station_*": the Ambient Weather station. Imperial units
        as stored (°F, %, mph, °, inHg, in, W/m², UV index).
      - AIR "o_1pst_*": the AirGradient (Open Air model O-1PST): PM2.5 (µg/m³, shown as
        an AQI) and CO2 (ppm). It sent nothing from 2026-11-24 17:04 until about 15:00
        on 2026-11-30 (a gap on its side; a gap like that shows on screen as stale).
    Colours copied from the user's Grafana dashboard "Cynthia Ave Air Quality" (export
    of 2026-11-30): its gauge thresholds for temperature, UV index and PM2.5 AQI
    (TEMP_STEPS, UV_STEPS, AQI_STEPS), with Grafana's dark-theme hex values for its
    named colours (from Grafana's createVisualizationColors.ts). The dashboard's
    temperature gauge reads the AirGradient's temperature; here the same thresholds
    colour the station's outdoor temperature. The AQI is the dashboard's own formula
    (`aqi`), not a fresh reading of the EPA tables.
    Freshness: Home Assistant writes a reading only when it changes, so one reading's age
    says nothing. Each source is judged by its newest reading of any kind (`heard`): the
    station's wind changes every minute or so, so if nothing from it is newer than
    STALE_AFTER (15 min), the station has stopped reporting. A stale source's numbers are
    drawn grey (no threshold colours) and its STATUS line says since when, in orange.
    If InfluxDB can't be reached, `draw` is called with snapshot None and shows the
    error instead of any numbers.
    OS upgrades: the Pi upgrades itself nightly (weather-display-os-upgrade.timer) and
    touches UPGRADE_STAMP on success. STATUS shows the days since then, orange past
    UPGRADE_WARN_DAYS, and "reboot needed" when apt has asked for one (REBOOT_FLAG).
    Times are shown in 12-hour form with AM/PM, in the Pi's local time zone.
    Layout (designed for 800x480; positions scale with the size, fonts with the height):
      top: date and time; left: outdoor temperature large, with feels-like, dew point and
      humidity; right: four tiles (wind, pressure, rain today, sun). Below a thin line
      (LINE_Y): two panels, each with a blue label, AIR (AQI over CO2) and, past a thin
      vertical line AIR_W further right, STATUS (the station's and the air sensor's last
      updates, the last OS upgrade, and "reboot needed" when due); then two pictures in
      the bottom-right corner, a 40 nearest the edge and robots left of it, as far from
      the side edge as from the bottom (images/, made by scripts/make_screen_images.py,
      cached by `corner_image`; which pictures go in which bottom corner is set by
      LEFT_PICTURES and RIGHT_PICTURES). A stale
      source's STATUS line drops its date ("6 days ago") when the full one wouldn't fit
      the panel. The "No weather data" screen keeps the pictures, the line and STATUS
      with the OS lines only.
"""

import os
from dataclasses import dataclass
from functools import cache
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw

from . import influx
from .fonts import font

STATION = "ripleys_weather_station"
AIR = "o_1pst"
# Measurements (Home Assistant units) that hold the sensors drawn below.
MEASUREMENTS = ["°F", "%", "mph", "°", "in", "in/h", "inHg", "W/m²", "Index", "ppm", "μg/m³"]
STALE_AFTER = 15 * 60  # seconds without any reading before a source counts as stopped

# Written by /usr/local/sbin/weather-display-os-upgrade (stamp) and by apt (reboot flag).
UPGRADE_STAMP = Path("/var/lib/weather-display/last-os-upgrade")
REBOOT_FLAG = Path("/var/run/reboot-required")
UPGRADE_WARN_DAYS = 3  # upgrades run nightly, so 3 days means several have failed

# Corner pictures: made from assets/ by scripts/make_screen_images.py (black background,
# PICTURE_H pixels high, the size for a 480-pixel-high screen; its HEIGHT matches).
# LEFT_PICTURES are drawn from the bottom-left corner rightwards, RIGHT_PICTURES from the
# bottom-right corner leftwards, PIC_GAP apart; either list may be empty.
IMAGES = Path(__file__).parent / "images"
PICTURE_H = 110
LEFT_PICTURES: list[str] = []
RIGHT_PICTURES = ["40s.png", "robots.png"]  # the 40 against the edge, robots left of it
PIC_GAP = 0.01  # between pictures in the same corner, fraction of the width
LINE_Y = 0.72  # the thin line above the AIR and STATUS panels, as a fraction of the height
AIR_W = 0.32  # AIR panel width (room for "CO₂ 1234 ppm"), fraction of the width; the
#               thin vertical line to STATUS follows it

WHITE, GREY, DIM, ORANGE, BLUE = "#ffffff", "#8a8a8a", "#3a3a3a", "#ffa040", "#66b3ff"
COMPASS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
           "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]

# Grafana's named colours, dark theme (grafana/grafana, packages/grafana-data/src/themes/
# createVisualizationColors.ts, read 2026-11-30).
G_GREEN, G_BLUE, G_ORANGE, G_RED, G_YELLOW = "#73BF69", "#5794F2", "#FF9830", "#F2495C", "#FADE2A"
G_SUPER_LIGHT_YELLOW, G_DARK_RED, G_SEMI_DARK_PURPLE = "#FFF899", "#C4162A", "#A352CC"
# Threshold steps as in the dashboard: (lowest value, colour); a value takes the colour
# of the last step it reaches (Grafana's absolute thresholds: value >= step).
TEMP_STEPS = [(None, G_BLUE), (65, G_GREEN), (80, G_ORANGE), (90, G_RED)]  # °F
UV_STEPS = [(None, G_GREEN), (2, G_YELLOW), (4, G_ORANGE), (6, G_RED)]
AQI_STEPS = [(None, G_GREEN), (51, G_SUPER_LIGHT_YELLOW), (101, "#EAB839"), (151, "#EF843C"),
             (201, G_DARK_RED), (251, G_SEMI_DARK_PURPLE)]


@dataclass(frozen=True)
class Snapshot:
    """The latest readings: {entity_id: (unix time, value)}, as influx.latest returns them."""

    readings: dict[str, tuple[int, float]]

    def value(self, source: str, name: str) -> float | None:
        """The value of sensor `<source>_<name>`, or None if there is none."""
        r = self.readings.get(f"{source}_{name}")
        return None if r is None else r[1]

    def heard(self, source: str) -> int | None:
        """Unix time of the source's newest reading of any sensor, or None if it has none."""
        times = [t for k, (t, _) in self.readings.items() if k.startswith(source + "_")]
        return max(times, default=None)


@dataclass(frozen=True)
class PiStatus:
    """The Pi's own upkeep: when the OS was last upgraded (Unix time) and if a reboot is due."""

    upgraded: float | None = None
    reboot_needed: bool = False


@cache
def corner_image(name: str, height: int) -> Image.Image:
    """Corner picture `name` from IMAGES as RGB, scaled to `height` pixels if it isn't already.

    Cached: each redraw reuses the same image. A missing file raises FileNotFoundError
    (the deploy copies images/ with the code).
    """
    img = Image.open(IMAGES / name).convert("RGB")
    if img.height != height:
        img = img.resize((round(img.width * height / img.height), height), Image.Resampling.LANCZOS)
    return img


def fetch(config: influx.Config) -> Snapshot:
    """Query InfluxDB for the latest station and AirGradient readings (one request).

    Raises what influx.query raises (no connection, bad login, query error).
    """
    return Snapshot(influx.latest(config, MEASUREMENTS, f"^({STATION}|{AIR})_"))


def read_pi_status(stamp: Path = UPGRADE_STAMP, reboot_flag: Path = REBOOT_FLAG) -> PiStatus:
    """Read the upgrade stamp's modification time and whether apt's reboot flag exists.

    A missing or unreadable stamp gives upgraded=None (shown as "none recorded").
    """
    try:
        upgraded = os.path.getmtime(stamp)
    except OSError:
        upgraded = None
    return PiStatus(upgraded, reboot_flag.exists())


def aqi(pm25: float | None) -> float | None:
    """PM2.5 (µg/m³) to AQI with the dashboard's piecewise-linear formula, or None if missing.

    A line-by-line copy of the Grafana math expression in "Cynthia Ave Air Quality" (each
    band scaled from its PM2.5 range onto its AQI range; above 500.4 it's 500; negative
    values give 0, as the expression's terms are then all zero).
    """
    if pm25 is None:
        return None
    a = pm25
    if 0 <= a <= 12.0:
        return 50.0 / 12.0 * a
    if 12.0 < a <= 35.4:
        return 50.0 / 23.4 * (a - 12.0) + 50.0
    if 35.4 < a <= 55.4:
        return 50.0 / 20.0 * (a - 35.4) + 100.0
    if 55.4 < a <= 150.4:
        return 50.0 / 95.0 * (a - 55.4) + 150.0
    if 150.4 < a <= 250.4:
        return 100.0 / 100.0 * (a - 150.4) + 200.0
    if 250.4 < a <= 350.4:
        return 100.0 / 100.0 * (a - 250.4) + 300.0
    if 350.4 < a <= 500.4:
        return 100.0 / 150.0 * (a - 350.4) + 400.0
    if a > 500.4:
        return 500.0
    return 0.0


def colour_for(value: float | None, steps: list[tuple[float | None, str]], default: str = WHITE) -> str:
    """The colour of the last threshold step `value` reaches; `default` if value is None."""
    if value is None:
        return default
    colour = steps[0][1]
    for lowest, c in steps[1:]:
        if value >= lowest:
            colour = c
    return colour


def fmt(v: float | None, digits: int = 0) -> str:
    """`v` with `digits` decimals, or "--" if missing."""
    return "--" if v is None else f"{v:.{digits}f}"


def clock(t: datetime) -> str:
    """12-hour time with AM/PM, no leading zero: "3:08 PM"."""
    return f"{t:%-I:%M %p}"


def compass(degrees: float | None) -> str:
    """16-point compass name for a wind direction in degrees (the direction it blows from)."""
    return "" if degrees is None else COMPASS[round(degrees / 22.5) % 16]


def age(seconds: float) -> str:
    """A short "how long ago": "5 min", "3 h", "6 days"."""
    if seconds < 3600:
        return f"{max(0, int(seconds // 60))} min"
    if seconds < 2 * 86400:
        return f"{int(seconds // 3600)} h"
    return f"{int(seconds // 86400)} days"


def status(name: str, heard: int | None, now: float, short: bool = False) -> tuple[str, bool]:
    """STATUS text for one source ("Station last update: 3:08 PM") and whether it is fresh.

    A stale source's text says when and how long ago ("...: Nov 24, 5:04 PM (6 days
    ago)"), or with `short` only how long ago ("...: 6 days ago"); `draw` uses the short
    form when the long one won't fit the STATUS panel.
    """
    label = f"{name} last update:"
    if heard is None:
        return f"{label} none", False
    when = datetime.fromtimestamp(heard)
    if now - heard > STALE_AFTER:
        if short:
            return f"{label} {age(now - heard)} ago", False
        return f"{label} {when:%b %-d}, {clock(when)} ({age(now - heard)} ago)", False
    return f"{label} {clock(when)}", True


def upgrade_text(pi: PiStatus, now: float) -> tuple[str, bool]:
    """STATUS text for the last OS upgrade ("Last OS update: 2 days ago") and whether it's recent."""
    if pi.upgraded is None:
        return "Last OS update: none recorded", False
    days = max(0, int((now - pi.upgraded) // 86400))
    return f"Last OS update: {days} day{'' if days == 1 else 's'} ago", days <= UPGRADE_WARN_DAYS


def draw(size: tuple[int, int], snapshot: Snapshot | None, now: datetime, error: str = "",
         pi: PiStatus | None = None) -> Image.Image:
    """Return the weather screen as an RGB image of `size` (width, height).

    `snapshot` None means the readings couldn't be fetched: the screen then shows the
    time and `error` instead of numbers. `now` is the local time shown and used for
    staleness. `pi` (default: nothing recorded) fills the OS-upgrade lines of the STATUS
    panel, which is drawn on both screens.
    """
    w, h = size
    X = lambda f: round(w * f)  # noqa: E731 - fraction of the width to pixels
    Y = lambda f: round(h * f)  # noqa: E731 - fraction of the height to pixels
    F = lambda px, bold=False: font(round(px * h / 480), bold)  # noqa: E731 - size at 480 high
    img = Image.new("RGB", size, "black")
    d = ImageDraw.Draw(img)
    t = now.timestamp()

    d.text((X(0.03), Y(0.06)), f"{now:%a %-d %b}", font=F(28), fill=GREY, anchor="lm")
    d.text((X(0.97), Y(0.06)), clock(now), font=F(34, True), fill=WHITE, anchor="rm")

    # Bottom section, below the line at LINE_Y: LEFT_PICTURES in the bottom-left corner
    # and RIGHT_PICTURES in the bottom-right, with equal space above and below, and as
    # far from the side edge as from the bottom (`margin`). Between them, two panels: AIR
    # (AQI, CO2) from `air_x`, a thin vertical line AIR_W further right, then STATUS (last
    # updates) from `status_x` to `status_end`. Each panel has a blue label on its first row.
    pic_h = round(PICTURE_H * h / 480)
    line_y = Y(LINE_Y)
    pic_y = line_y + (h - line_y - pic_h) // 2
    margin = h - (pic_y + pic_h)  # 12 px on the 800x480 screen
    x_left, x_right = margin, w - margin  # free space runs between them
    for name in LEFT_PICTURES:
        pic = corner_image(name, pic_h)
        img.paste(pic, (x_left, pic_y))
        x_left += pic.width + X(PIC_GAP)
    for name in RIGHT_PICTURES:
        pic = corner_image(name, pic_h)
        x_right -= pic.width
        img.paste(pic, (x_right, pic_y))
        x_right -= X(PIC_GAP)
    # Text keeps the usual 0.03 side margin where there's no picture.
    air_x = max(x_left - X(PIC_GAP) + X(0.02), X(0.03)) if LEFT_PICTURES else X(0.03)
    status_end = min(x_right + X(PIC_GAP) - X(0.02), X(0.97)) if RIGHT_PICTURES else X(0.97)
    divider_x = air_x + X(AIR_W)
    status_x = divider_x + X(0.03)
    label_y = Y(0.755)
    d.line([(X(0.03), line_y), (X(0.97), line_y)], fill=DIM, width=2)
    d.text((status_x, label_y), "STATUS", font=F(18, True), fill=BLUE, anchor="lm")

    def status_lines(lines: list[tuple[str, bool]]) -> None:
        """Draw STATUS lines (text, fresh) top to bottom: grey if fresh, else orange."""
        for i, (text, ok) in enumerate(lines):
            d.text((status_x, Y(0.805 + 0.046 * i)), text, font=F(17), fill=GREY if ok else ORANGE, anchor="lm")

    # The Pi's upkeep, last in STATUS: the last OS upgrade, and a reboot reminder if due.
    pi = pi or PiStatus()
    upkeep = [upgrade_text(pi, t)] + ([("reboot needed", False)] if pi.reboot_needed else [])

    if snapshot is None:
        d.text((X(0.5), Y(0.42)), "No weather data", font=F(56, True), fill=ORANGE, anchor="mm")
        d.multiline_text((X(0.5), Y(0.6)), error[:120] or "InfluxDB unreachable", font=F(22),
                         fill=GREY, anchor="mm", align="center")
        status_lines(upkeep)
        return img

    # Each source's last update, in the short form if the long one won't fit the panel.
    room = status_end - status_x

    def source_status(name: str, heard: int | None) -> tuple[str, bool]:
        text, ok = status(name, heard, t)
        return status(name, heard, t, short=True) if d.textlength(text, font=F(17)) > room else (text, ok)

    station_text, station_ok = source_status("Station", snapshot.heard(STATION))
    air_text, air_ok = source_status("Air", snapshot.heard(AIR))
    main = WHITE if station_ok else GREY
    s = lambda name: snapshot.value(STATION, name)  # noqa: E731
    # Threshold colours only for fresh data; stale numbers stay grey.
    coloured = lambda v, steps: colour_for(v, steps) if station_ok else GREY  # noqa: E731

    # Left: temperature.
    temp = s("temperature")
    d.text((X(0.25), Y(0.34)), f"{fmt(temp, 1)}°", font=F(120, True), fill=coloured(temp, TEMP_STEPS),
           anchor="mm")
    d.text((X(0.25), Y(0.55)), f"feels {fmt(s('feels_like'), 1)}°   dew {fmt(s('dew_point'), 1)}°",
           font=F(26), fill=main, anchor="mm")
    d.text((X(0.25), Y(0.63)), f"humidity {fmt(s('humidity'))}%", font=F(26), fill=main, anchor="mm")

    # Right: 2x2 tiles, each a label, a big value (with its colour) and a detail line.
    direction = compass(s("wind_direction"))
    uv = s("uv_index")
    tiles = [
        ("WIND", f"{fmt(s('wind_speed'), 1)} mph", main, f"{direction}  gust {fmt(s('wind_gust'), 1)}"),
        ("PRESSURE", fmt(s("relative_pressure"), 2), main, "inHg"),
        ("RAIN TODAY", f"{fmt(s('daily_rain'), 2)} in", main, f"rate {fmt(s('precipitation_intensity'), 2)} in/h"),
        ("SUN", f"UV {fmt(uv)}", coloured(uv, UV_STEPS), f"{fmt(s('irradiance'))} W/m²"),
    ]
    for i, (label, big, colour, detail) in enumerate(tiles):
        x0, y0 = X(0.52 + 0.24 * (i % 2)), Y(0.14 + 0.27 * (i // 2))
        d.text((x0, y0), label, font=F(18, True), fill=BLUE)
        d.text((x0, y0 + Y(0.06)), big, font=F(38, True), fill=colour)
        d.text((x0, y0 + Y(0.165)), detail, font=F(20), fill=main)

    # AIR panel: AQI over CO2. The AQI is rounded first, so its colour matches the number shown.
    d.line([(divider_x, line_y + Y(0.03)), (divider_x, h - Y(0.03))], fill=DIM, width=2)
    a = lambda name: snapshot.value(AIR, name)  # noqa: E731
    index = aqi(a("pm2_5"))
    index = None if index is None else round(index)
    d.text((air_x, label_y), "AIR", font=F(18, True), fill=BLUE, anchor="lm")
    d.text((air_x, Y(0.835)), f"AQI {fmt(index)}", font=F(30, True),
           fill=colour_for(index, AQI_STEPS) if air_ok else GREY, anchor="lm")
    d.text((air_x, Y(0.925)), f"CO₂ {fmt(a('carbon_dioxide'))} ppm", font=F(30, True),
           fill=WHITE if air_ok else GREY, anchor="lm")

    # STATUS panel: when each source last reported (stale ones orange), then the upkeep.
    status_lines([(station_text, station_ok), (air_text, air_ok)] + upkeep)
    return img
