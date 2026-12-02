"""Read the latest sensor values from InfluxDB 1.x (InfluxQL over HTTP), stdlib only.

Summary:
    The data half of the display: `latest(config, measurements, entity_regex)` returns the
    newest value and its time for every matching Home Assistant sensor, and
    `latest_text(config, measurements)` the newest text state of sensors that aren't
    numbers (the sun's next rising and setting times). Used by weather_display.weather to
    fetch the readings for each redraw and, hourly, the sun times for light/dark mode.

Details:
    - Settings come from environment variables (`Config.from_env`): INFLUX_URL, INFLUX_DB,
      INFLUX_USER, INFLUX_PASSWORD, as in .env.example. On the Pi, systemd loads them from
      /etc/weather-display/env (root-only, installed by provision.sh from the Mac's .env).
      On the Mac, `Config.from_env_file(".env")` reads the same file directly.
    - Home Assistant's InfluxDB schema (seen 2026-11-30 on the homeassistant database):
      one measurement per unit of measurement ("°F", "mph", ...) or, for sensors without
      a unit, per entity ("sensor.o_1pst_voc_index"); the sensor is the `entity_id` tag
      (without its "sensor." prefix); the number is the `value` field. Home Assistant
      writes only when a value changes, so a value's time is when it last *changed*, not
      when it was last read: an unchanged reading can be hours old and still current.
    - The query has no time bound: `last()` over all history (0.2 s on dax-mini for the
      ~60 weather series, measured 2026-11-30), so readings that rarely change (lifetime
      rain) are still found.
    - Uses the GET /query endpoint with HTTP basic auth and epoch=s (Unix seconds).
      Errors raise: urllib.error.URLError / OSError for no connection or HTTP errors
      (including 401 for a bad login), InfluxError for an error InfluxDB reports in the
      response body.
    Never logs or prints the password.
"""

import base64
import json
import os
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

TIMEOUT = 20  # seconds per request; the display retries at the next minute


class InfluxError(RuntimeError):
    """InfluxDB answered, but reported an error for the query."""


@dataclass(frozen=True)
class Config:
    """Where InfluxDB is and how to log in. `repr` hides the password."""

    url: str
    db: str
    user: str
    password: str

    def __repr__(self) -> str:
        return f"Config(url={self.url!r}, db={self.db!r}, user={self.user!r}, password=***)"

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "Config":
        """Build from INFLUX_* variables (default: the process environment).

        Raises KeyError naming the first missing variable.
        """
        env = os.environ if env is None else env
        return cls(env["INFLUX_URL"].rstrip("/"), env["INFLUX_DB"], env["INFLUX_USER"],
                   env["INFLUX_PASSWORD"])

    @classmethod
    def from_env_file(cls, path: Path) -> "Config":
        """Build from a KEY=value file (.env); blank lines and # comments are skipped.

        Values may be wrapped in single or double quotes. Raises OSError if the file
        can't be read and KeyError if a variable is missing.
        """
        env = {}
        for line in Path(path).read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                env[key.strip()] = value.strip().strip("'\"")
        return cls.from_env(env)


def query(config: Config, q: str) -> list[dict]:
    """Run one InfluxQL query and return its result's series (empty list if no data).

    Each series is InfluxDB's JSON: {"name", "tags", "columns", "values"}. Raises
    InfluxError if InfluxDB reports an error, and urllib/OSError on connection or HTTP
    failure.
    """
    url = f"{config.url}/query?" + urllib.parse.urlencode({"db": config.db, "q": q, "epoch": "s"})
    auth = base64.b64encode(f"{config.user}:{config.password}".encode()).decode()
    req = urllib.request.Request(url, headers={"Authorization": "Basic " + auth})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        body = json.load(resp)
    if "error" in body:
        raise InfluxError(body["error"])
    series = []
    for result in body.get("results", []):
        if "error" in result:
            raise InfluxError(result["error"])
        series.extend(result.get("series", []))
    return series


def latest(config: Config, measurements: list[str], entity_regex: str) -> dict[str, tuple[int, float]]:
    """Return {entity_id: (unix time, value)} for the newest `value` of each matching sensor.

    `measurements` are the measurement names to search (units or "sensor.x" names);
    `entity_regex` is an InfluxQL regex body matched against the entity_id tag (it must
    not contain "/"). Sensors with no data are absent from the result.
    """
    q = f"SELECT last(value) FROM {quoted(measurements)} WHERE entity_id =~ /{entity_regex}/ GROUP BY entity_id"
    out = {}
    for s in query(config, q):
        t, v = s["values"][0]
        if v is not None:
            out[s["tags"]["entity_id"]] = (int(t), float(v))
    return out


def latest_text(config: Config, measurements: list[str], field: str = "state") -> dict[str, str]:
    """Return {measurement: text} for the newest string `field` of each measurement.

    For Home Assistant sensors whose state isn't a number, such as the sun's next rising
    time ("sensor.sun_next_rising", state "2026-12-02T14:41:32+00:00"): HA writes those
    to a measurement named after the entity, with the text in the `state` field.
    Measurements with no data are absent from the result.
    """
    series = query(config, f'SELECT last("{field}") FROM {quoted(measurements)}')
    return {s["name"]: s["values"][0][1] for s in series if s["values"][0][1] is not None}


def quoted(measurements: list[str]) -> str:
    """Measurement names as a comma-separated InfluxQL list of double-quoted identifiers."""
    return ",".join('"' + m.replace('"', '\\"') + '"' for m in measurements)
