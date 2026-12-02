"""Tests of the InfluxDB client (weather_display.influx) and the weather screen (weather_display.weather).

Details:
    A fake InfluxDB (http.server on localhost, in a thread) answers /query with canned
    JSON in InfluxDB 1.x's format (the readings, or the sun times for a query naming
    them) and records each request, so no real database is needed. Checks:
      - settings parse from a .env-style file, and the password stays out of repr;
      - `latest` sends basic auth and a GROUP BY entity_id query, and returns
        {entity_id: (time, value)}; an error in the response raises InfluxError;
        `latest_text` returns each measurement's newest text state;
      - fetch_sun parses Home Assistant's sun times; is_daytime and theme_for pick light
        between sunrise and sunset and dark otherwise, also from stale times, and dark
        with none; the light theme's greys are Grafana's;
      - Snapshot.heard is a source's newest reading; status ("<Source> last update: ...")
        marks a source stale after STALE_AFTER, with a short form for a narrow STATUS panel;
        compass, age and the 12-hour clock format as shown on screen;
      - the corner pictures exist at the height scripts/make_screen_images.py makes,
        take each mode's background, and rescale for other screen heights;
      - the AQI matches the dashboard's formula at band edges and midpoints, and the
        temperature, UV and AQI colours follow the dashboard's thresholds;
      - the OS-upgrade STATUS lines read the stamp and reboot flag and counts whole days;
      - `draw` returns a full-size image with data, stale data and no data, in both
        modes, with the mode's background;
      - `python -m weather_display --once --env-file` fetches the readings and the sun
        times from the fake server and writes a full frame; with the server unreachable
        it still writes a frame (the "No weather data" screen).
"""

import base64
import json
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import pytest
from PIL import Image, ImageColor

from weather_display import __main__ as cli
from weather_display import influx, weather

NOW = 1_796_079_000  # 2026-11-30 ~14:50 PST, Unix seconds


def series(unit: str, entity: str, t: int, v: float) -> dict:
    """One series as InfluxDB returns it for SELECT last(value) ... GROUP BY entity_id."""
    return {"name": unit, "tags": {"entity_id": entity}, "columns": ["time", "last"], "values": [[t, v]]}


READINGS = [
    series("°F", "ripleys_weather_station_temperature", NOW - 30, 65.7),
    series("%", "ripleys_weather_station_humidity", NOW - 3000, 86),
    series("mph", "ripleys_weather_station_wind_speed", NOW - 20, 1.3),
    series("°", "ripleys_weather_station_wind_direction", NOW - 20, 190),
    series("ppm", "o_1pst_carbon_dioxide", NOW - 6 * 86400, 441),
]


# Home Assistant's sun entities as InfluxDB returns SELECT last("state"): the next sunrise
# 2026-12-01 06:40 PST and sunset 16:43 PST, as UTC ISO text.
RISING, SETTING = "2026-12-01T14:40:40+00:00", "2026-12-02T00:43:02+00:00"
SUN = [{"name": weather.SUN_RISING, "columns": ["time", "last"], "values": [[NOW - 86000, RISING]]},
       {"name": weather.SUN_SETTING, "columns": ["time", "last"], "values": [[NOW - 50000, SETTING]]}]


@pytest.fixture
def fake_influx():
    """Run a fake InfluxDB; yields (server url, list of received requests, response body setter).

    A query naming the sun entities gets SUN; any other gets the current `body`.
    """
    requests, body = [], {"results": [{"statement_id": 0, "series": READINGS}]}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            """Record the request and answer with the sun times or the current `body`."""
            query = parse_qs(urlparse(self.path).query)
            requests.append({"path": urlparse(self.path).path, "query": query,
                             "auth": self.headers.get("Authorization")})
            sun = weather.SUN_RISING in query.get("q", [""])[0]
            data = json.dumps({"results": [{"statement_id": 0, "series": SUN}]} if sun else body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):  # keep test output quiet
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", requests, body
    server.shutdown()


def config_for(url: str) -> influx.Config:
    """Settings pointing at the fake server, user "reader", password "s3cret"."""
    return influx.Config(url, "homeassistant", "reader", "s3cret")


def test_env_file_and_repr(tmp_path):
    """KEY=value lines (quotes, comments, blanks) parse; repr hides the password."""
    f = tmp_path / ".env"
    f.write_text('# comment\n\nINFLUX_URL=http://h:8086/\nINFLUX_DB=homeassistant\n'
                 'INFLUX_USER="reader"\nINFLUX_PASSWORD=\'s3cret\'\n')
    c = influx.Config.from_env_file(f)
    assert c == influx.Config("http://h:8086", "homeassistant", "reader", "s3cret")
    assert "s3cret" not in repr(c)
    with pytest.raises(KeyError):
        influx.Config.from_env({"INFLUX_URL": "x"})


def test_latest(fake_influx):
    """latest() authenticates, asks for last(value) by entity_id, and maps the series."""
    url, requests, _ = fake_influx
    got = influx.latest(config_for(url), ["°F", "mph"], "^ripleys_weather_station_")
    assert got["ripleys_weather_station_temperature"] == (NOW - 30, 65.7)
    assert got["o_1pst_carbon_dioxide"] == (NOW - 6 * 86400, 441.0)
    req = requests[0]
    assert req["path"] == "/query"
    assert req["auth"] == "Basic " + base64.b64encode(b"reader:s3cret").decode()
    assert req["query"]["db"] == ["homeassistant"] and req["query"]["epoch"] == ["s"]
    q = req["query"]["q"][0]
    assert q.startswith('SELECT last(value) FROM "°F","mph" WHERE entity_id =~ /^ripleys')
    assert q.endswith("GROUP BY entity_id")


def test_latest_text_and_fetch_sun(fake_influx):
    """latest_text asks for last("state") by measurement; fetch_sun turns the texts into times."""
    url, requests, _ = fake_influx
    got = influx.latest_text(config_for(url), [weather.SUN_RISING, weather.SUN_SETTING])
    assert got == {weather.SUN_RISING: RISING, weather.SUN_SETTING: SETTING}
    assert requests[0]["query"]["q"][0] == 'SELECT last("state") FROM "sensor.sun_next_rising","sensor.sun_next_setting"'
    sun = weather.fetch_sun(config_for(url))
    assert sun == weather.SunTimes(datetime.fromisoformat(RISING).timestamp(),
                                   datetime.fromisoformat(SETTING).timestamp())


def test_day_and_night():
    """Light from sunrise to sunset, dark otherwise, also with times days old; dark with none."""
    rise, sets = datetime.fromisoformat(RISING).timestamp(), datetime.fromisoformat(SETTING).timestamp()
    # As Home Assistant reports them at night (both ahead, sunrise first) and by day
    # (sunrise moved on to tomorrow, sunset still ahead).
    night = weather.SunTimes(rise, sets)
    day = weather.SunTimes(rise + weather.DAY, sets)
    assert not weather.is_daytime(night, rise - 60)
    assert weather.is_daytime(day, rise + 60)
    # Times not refreshed since the night before: passed ones roll on by whole days.
    assert weather.is_daytime(night, rise + 60)
    assert not weather.is_daytime(night, sets + 60)
    assert weather.is_daytime(night, rise + 3 * weather.DAY + 3600)
    assert not weather.is_daytime(night, sets + 3 * weather.DAY + 3600)
    assert weather.next_after(100.0, 50.0) == 100.0
    assert weather.next_after(100.0, 100.0) == 100.0 + weather.DAY
    assert weather.theme_for(day, rise + 60) is weather.LIGHT
    assert weather.theme_for(night, rise - 60) is weather.DARK
    assert weather.theme_for(None, rise + 60) is weather.DARK


def test_themes():
    """Light greys are Grafana's rgba(36, 41, 46, a) on white; colour names resolve per theme."""
    assert weather.LIGHT.text == "#24292e"
    assert weather.LIGHT.secondary == "#5b5e62"  # 0.75: (36*.75+255*.25, ...) rounded
    assert weather.LIGHT.line == "#bdbfc0"  # 0.3
    assert weather.DARK.colour("green") == "#73BF69" and weather.LIGHT.colour("green") == "#56A64B"
    assert weather.LIGHT.colour("#EAB839") == "#EAB839"
    assert weather.LIGHT.colour("text") == weather.LIGHT.text
    for theme in (weather.DARK, weather.LIGHT):
        for steps in (weather.TEMP_STEPS, weather.UV_STEPS, weather.AQI_STEPS):
            for _, name in steps:
                assert theme.colour(name).startswith("#")


def test_influx_error(fake_influx):
    """An error inside the response body raises InfluxError."""
    url, _, body = fake_influx
    body.clear()
    body["results"] = [{"statement_id": 0, "error": "database not found"}]
    with pytest.raises(influx.InfluxError, match="database not found"):
        influx.query(config_for(url), "SHOW MEASUREMENTS")


def test_snapshot_and_status():
    """heard() is the newest reading per source; status() goes stale after STALE_AFTER."""
    snap = weather.Snapshot({s["tags"]["entity_id"]: tuple(s["values"][0]) for s in READINGS})
    assert snap.heard(weather.STATION) == NOW - 20
    assert snap.heard(weather.AIR) == NOW - 6 * 86400
    assert snap.heard("nothing") is None
    assert snap.value(weather.STATION, "humidity") == 86
    assert snap.value(weather.STATION, "uv_index") is None
    text, ok = weather.status("Station", NOW - 20, NOW)
    assert ok and text == "Station last update: " + weather.clock(datetime.fromtimestamp(NOW - 20))
    text, ok = weather.status("Air", NOW - 6 * 86400, NOW)
    assert not ok and text.startswith("Air last update: ") and text.endswith("(6 days ago)")
    assert weather.status("Air", None, NOW) == ("Air last update: none", False)
    assert weather.status("Air", NOW - 6 * 86400, NOW, short=True) == ("Air last update: 6 days ago", False)
    # `short` only changes a stale source's text.
    assert weather.status("Station", NOW - 20, NOW, short=True) == weather.status("Station", NOW - 20, NOW)


def test_corner_images():
    """The corner pictures exist at the 480-high size the make script writes, and rescale."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("make_screen_images",
                                                  weather.IMAGES.parents[2] / "scripts/make_screen_images.py")
    make = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(make)
    assert make.HEIGHT == weather.PICTURE_H
    for name in ("robots.png", "40s.png"):
        assert Image.open(weather.IMAGES / name).mode == "RGBA"  # kept transparent
        dark = weather.corner_image(name, weather.PICTURE_H, weather.DARK.background)
        light = weather.corner_image(name, weather.PICTURE_H, weather.LIGHT.background)
        assert dark.mode == light.mode == "RGB" and dark.height == weather.PICTURE_H
        # Some of each picture is transparent, so the two backgrounds show through.
        assert dark.tobytes() != light.tobytes()
        assert weather.corner_image(name, 55).height == 55


@pytest.mark.parametrize("pm,index", [
    (None, None), (-1, 0), (0, 0), (6, 25), (12.0, 50), (23.7, 75), (35.4, 100),
    (45.4, 125), (55.4, 150), (102.9, 175), (150.4, 200), (200.4, 250), (300.4, 350),
    (425.4, 450), (500.4, 500), (900, 500)])
def test_aqi_matches_dashboard_formula(pm, index):
    """Band edges and midpoints of the dashboard's PM2.5 -> AQI expression."""
    got = weather.aqi(pm)
    assert got == index if index is None else got == pytest.approx(index)


@pytest.mark.parametrize("steps,value,colour", [
    (weather.TEMP_STEPS, 64.9, "blue"), (weather.TEMP_STEPS, 65, "green"),
    (weather.TEMP_STEPS, 80, "orange"), (weather.TEMP_STEPS, 95, "red"),
    (weather.UV_STEPS, 0, "green"), (weather.UV_STEPS, 2, "yellow"),
    (weather.UV_STEPS, 5, "orange"), (weather.UV_STEPS, 11, "red"),
    (weather.AQI_STEPS, 50, "green"), (weather.AQI_STEPS, 51, "super-light-yellow"),
    (weather.AQI_STEPS, 101, "#EAB839"), (weather.AQI_STEPS, 151, "#EF843C"),
    (weather.AQI_STEPS, 201, "dark-red"), (weather.AQI_STEPS, 300, "semi-dark-purple"),
    (weather.TEMP_STEPS, None, "text")])
def test_threshold_colours(steps, value, colour):
    """Each value takes the colour of the last dashboard step it reaches (>=)."""
    assert weather.colour_for(value, steps) == colour


def test_clock_is_12_hour():
    """Times show as 12-hour with AM/PM and no leading zero."""
    assert weather.clock(datetime(2026, 11, 30, 0, 5)) == "12:05 AM"
    assert weather.clock(datetime(2026, 11, 30, 15, 8)) == "3:08 PM"


def test_os_upgrade_footer(tmp_path):
    """read_pi_status reads the stamp and reboot flag; upgrade_text counts whole days."""
    stamp, flag = tmp_path / "last-os-upgrade", tmp_path / "reboot-required"
    assert weather.read_pi_status(stamp, flag) == weather.PiStatus(None, False)
    stamp.touch()
    flag.touch()
    pi = weather.read_pi_status(stamp, flag)
    assert pi.reboot_needed and pi.upgraded == stamp.stat().st_mtime
    assert weather.upgrade_text(weather.PiStatus(NOW - 3600), NOW) == ("Last OS update: 0 days ago", True)
    assert weather.upgrade_text(weather.PiStatus(NOW - 86400), NOW) == ("Last OS update: 1 day ago", True)
    assert weather.upgrade_text(weather.PiStatus(NOW - 4 * 86400), NOW) == ("Last OS update: 4 days ago", False)
    assert weather.upgrade_text(weather.PiStatus(), NOW) == ("Last OS update: none recorded", False)


@pytest.mark.parametrize("deg,name", [(0, "N"), (190, "S"), (348, "NNW"), (349, "N"), (None, "")])
def test_compass(deg, name):
    """Directions round to the nearest of 16 points; 348.75 and up wraps to N."""
    assert weather.compass(deg) == name


@pytest.mark.parametrize("s,text", [(59, "0 min"), (600, "10 min"), (7200, "2 h"), (6 * 86400, "6 days")])
def test_age(s, text):
    """Ages under an hour in min, under two days in h, then days."""
    assert weather.age(s) == text


def test_draw_sizes():
    """draw() fills the requested size with data, with everything stale, and with no data."""
    snap = weather.Snapshot({s["tags"]["entity_id"]: tuple(s["values"][0]) for s in READINGS})
    now = datetime.fromtimestamp(NOW)
    assert weather.draw((800, 480), snap, now).size == (800, 480)
    assert weather.draw((800, 480), snap, datetime.fromtimestamp(NOW + 86400)).size == (800, 480)
    assert weather.draw((640, 480), None, now, "URLError: refused").size == (640, 480)
    pi = weather.PiStatus(NOW - 5 * 86400, reboot_needed=True)
    assert weather.draw((800, 480), snap, now, pi=pi).size == (800, 480)
    for theme in (weather.DARK, weather.LIGHT):
        for s in (snap, None):
            img = weather.draw((800, 480), s, now, "URLError: refused", theme=theme)
            assert img.size == (800, 480)
            assert img.getpixel((400, 470)) == ImageColor.getrgb(theme.background)


def fake_fb(tmp_path):
    """A fake sysfs folder for an 800x480, 16 bpp framebuffer."""
    d = tmp_path / "fb0"
    d.mkdir()
    (d / "virtual_size").write_text("800,480\n")
    (d / "bits_per_pixel").write_text("16\n")
    (d / "stride").write_text("1600\n")
    return d


def test_once_fetches_and_draws(tmp_path, fake_influx):
    """--once with --env-file asks the fake InfluxDB for the readings and the sun times, and writes a full frame."""
    url, requests, _ = fake_influx
    env = tmp_path / ".env"
    env.write_text(f"INFLUX_URL={url}\nINFLUX_DB=homeassistant\nINFLUX_USER=r\nINFLUX_PASSWORD=p\n")
    device = tmp_path / "fb.raw"
    cli.main(["--once", "--env-file", str(env), "--device", str(device), "--sysfs", str(fake_fb(tmp_path))])
    assert len(requests) == 2 and weather.SUN_RISING in requests[1]["query"]["q"][0]
    assert len(device.read_bytes()) == 800 * 480 * 2


def test_once_without_influx_still_draws(tmp_path):
    """With InfluxDB unreachable, --once still writes a frame (the "No weather data" screen)."""
    env = tmp_path / ".env"
    env.write_text("INFLUX_URL=http://127.0.0.1:9\nINFLUX_DB=d\nINFLUX_USER=r\nINFLUX_PASSWORD=p\n")
    device = tmp_path / "fb.raw"
    cli.main(["--once", "--env-file", str(env), "--device", str(device), "--sysfs", str(fake_fb(tmp_path))])
    assert len(device.read_bytes()) == 800 * 480 * 2
