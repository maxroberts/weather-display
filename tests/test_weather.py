"""Tests of the InfluxDB client (weather_display.influx) and the weather screen (weather_display.weather).

Details:
    A fake InfluxDB (http.server on localhost, in a thread) answers /query with canned
    JSON in InfluxDB 1.x's format and records each request, so no real database is
    needed. Checks:
      - settings parse from a .env-style file, and the password stays out of repr;
      - `latest` sends basic auth and a GROUP BY entity_id query, and returns
        {entity_id: (time, value)}; an error in the response raises InfluxError;
      - Snapshot.heard is a source's newest reading; status ("<Source> last update: ...")
        marks a source stale after STALE_AFTER, with a short form for a narrow STATUS panel;
        compass, age and the 12-hour clock format as shown on screen;
      - the corner pictures exist at the height scripts/make_screen_images.py makes,
        with a black background, and rescale for other screen heights;
      - the AQI matches the dashboard's formula at band edges and midpoints, and the
        temperature, UV and AQI colours follow the dashboard's thresholds;
      - the OS-upgrade STATUS lines read the stamp and reboot flag and counts whole days;
      - `draw` returns a full-size image with data, stale data and no data;
      - `python -m weather_display --once --env-file` fetches from the fake server and
        writes a full frame; with the server unreachable it still writes a frame (the
        "No weather data" screen).
"""

import base64
import json
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import pytest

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


@pytest.fixture
def fake_influx():
    """Run a fake InfluxDB; yields (server url, list of received requests, response body setter)."""
    requests, body = [], {"results": [{"statement_id": 0, "series": READINGS}]}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            """Record the request and answer with the current `body`."""
            requests.append({"path": urlparse(self.path).path, "query": parse_qs(urlparse(self.path).query),
                             "auth": self.headers.get("Authorization")})
            data = json.dumps(body).encode()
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
        img = weather.corner_image(name, weather.PICTURE_H)
        assert img.mode == "RGB" and img.height == weather.PICTURE_H
        assert img.getpixel((0, 0)) == (0, 0, 0)  # background made black, not white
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
    (weather.TEMP_STEPS, 64.9, weather.G_BLUE), (weather.TEMP_STEPS, 65, weather.G_GREEN),
    (weather.TEMP_STEPS, 80, weather.G_ORANGE), (weather.TEMP_STEPS, 95, weather.G_RED),
    (weather.UV_STEPS, 0, weather.G_GREEN), (weather.UV_STEPS, 2, weather.G_YELLOW),
    (weather.UV_STEPS, 5, weather.G_ORANGE), (weather.UV_STEPS, 11, weather.G_RED),
    (weather.AQI_STEPS, 50, weather.G_GREEN), (weather.AQI_STEPS, 51, weather.G_SUPER_LIGHT_YELLOW),
    (weather.AQI_STEPS, 101, "#EAB839"), (weather.AQI_STEPS, 151, "#EF843C"),
    (weather.AQI_STEPS, 201, weather.G_DARK_RED), (weather.AQI_STEPS, 300, weather.G_SEMI_DARK_PURPLE),
    (weather.TEMP_STEPS, None, weather.WHITE)])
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


def fake_fb(tmp_path):
    """A fake sysfs folder for an 800x480, 16 bpp framebuffer."""
    d = tmp_path / "fb0"
    d.mkdir()
    (d / "virtual_size").write_text("800,480\n")
    (d / "bits_per_pixel").write_text("16\n")
    (d / "stride").write_text("1600\n")
    return d


def test_once_fetches_and_draws(tmp_path, fake_influx):
    """--once with --env-file queries the fake InfluxDB once and writes a full frame."""
    url, requests, _ = fake_influx
    env = tmp_path / ".env"
    env.write_text(f"INFLUX_URL={url}\nINFLUX_DB=homeassistant\nINFLUX_USER=r\nINFLUX_PASSWORD=p\n")
    device = tmp_path / "fb.raw"
    cli.main(["--once", "--env-file", str(env), "--device", str(device), "--sysfs", str(fake_fb(tmp_path))])
    assert len(requests) == 1
    assert len(device.read_bytes()) == 800 * 480 * 2


def test_once_without_influx_still_draws(tmp_path):
    """With InfluxDB unreachable, --once still writes a frame (the "No weather data" screen)."""
    env = tmp_path / ".env"
    env.write_text("INFLUX_URL=http://127.0.0.1:9\nINFLUX_DB=d\nINFLUX_USER=r\nINFLUX_PASSWORD=p\n")
    device = tmp_path / "fb.raw"
    cli.main(["--once", "--env-file", str(env), "--device", str(device), "--sysfs", str(fake_fb(tmp_path))])
    assert len(device.read_bytes()) == 800 * 480 * 2
