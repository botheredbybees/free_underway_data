import datetime as dt
import math
import os

import requests

from .errors import NoPosition, NothingToDo
from .net import HTTP_TIMEOUT, erddap_url, parse_erddap_csv


def read_position(path, now, columns, time_format, max_age_hours=3.0):
    """Last valid (time, lat, lon) in the underway merger 1-minute CSV, or raise NoPosition.

    Only the tail of the file is read. The file is rebuilt in place every hour, so a half-written last line is skipped."""
    try:
        with open(path, 'rb') as f:
            header = f.readline().decode('utf-8', 'replace').strip().split(',')
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(size - 65536, 0))
            tail = f.read().decode('utf-8', 'replace').splitlines()
    except FileNotFoundError:
        raise NothingToDo(f'cannot read {path}: it does not exist yet')
    except OSError as e:
        raise NoPosition(f'cannot read {path}: {e}')
    try:
        i_t, i_lat, i_lon = (header.index(c) for c in columns)
    except ValueError:
        raise NoPosition(f'{path}: columns {columns} not all in the header')
    for line in reversed(tail):
        cells = line.split(',')
        if len(cells) <= max(i_t, i_lat, i_lon):
            continue
        try:
            t = dt.datetime.strptime(cells[i_t], time_format).replace(tzinfo=dt.timezone.utc)
            lat, lon = float(cells[i_lat]), float(cells[i_lon])
        except ValueError:
            continue
        if not (math.isfinite(lat) and math.isfinite(lon)) or abs(lat) > 90 or abs(lon) > 360:
            continue
        age = (now - t).total_seconds() / 3600.0
        if age > max_age_hours:
            raise NoPosition(f'newest position in {path} is {age:.1f} h old (limit {max_age_hours} h)')
        if lon > 180.0 or lon < -180.0:
            lon = ((lon + 180.0) % 360.0) - 180.0
        return t, lat, lon
    raise NoPosition(f'no valid position in the tail of {path}')


def _iso(text):
    return dt.datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(dt.timezone.utc)


def _fresh(t, lat, lon, now, max_age_hours, where):
    age = (now - t).total_seconds() / 3600.0
    if age > max_age_hours:
        raise NoPosition(f"newest position from {where} is {age:.1f} h old (limit {max_age_hours} h)")
    return t, float(lat), float(lon)


def _erddap_reader(cfg, get):
    c = cfg["columns"]

    def read(voyage_dir, now):
        url = erddap_url(cfg["url"].rstrip("/"), cfg["dataset"], "tabledap",
                         f'{c["time"]},{c["latitude"]},{c["longitude"]}&orderByMax("{c["time"]}")')
        try:
            r = get(url, timeout=HTTP_TIMEOUT)
            r.raise_for_status()
        except requests.RequestException as e:
            raise NoPosition(f"position request to ERDDAP failed: {e}")
        _cols, _units, rows = parse_erddap_csv(r.text)
        if not rows:
            raise NoPosition("ERDDAP returned no position row")
        row = rows[-1]
        return _fresh(_iso(row[c["time"]]), row[c["latitude"]], row[c["longitude"]], now, cfg["max_age_hours"], "ERDDAP")
    return read


def _influx_reader(cfg, post, environ):
    def read(voyage_dir, now):
        headers = {"Authorization": f"Token {environ.get(cfg.get('token_env', 'INFLUX_TOKEN'), '')}", "Content-Type": "application/json",
                   "Accept": "application/csv"}
        try:
            r = post(cfg["url"].rstrip("/") + "/api/v2/query", params={"org": cfg["org"]}, headers=headers,
                     json={"query": cfg["query"], "type": "flux"}, timeout=30)
            r.raise_for_status()
        except requests.RequestException as e:
            raise NoPosition(f"position query to InfluxDB failed: {e}")
        lines = [ln for ln in r.text.splitlines() if ln.strip() and not ln.startswith("#")]
        if len(lines) < 2:
            raise NoPosition("InfluxDB returned no position row")
        head, last = lines[0].split(","), lines[-1].split(",")
        try:
            i = [head.index(k) for k in ("_time", "latitude", "longitude")]
        except ValueError:
            raise NoPosition("the Flux query must return the columns _time, latitude and longitude")
        return _fresh(_iso(last[i[0]]), last[i[1]], last[i[2]], now, cfg["max_age_hours"], "InfluxDB")
    return read


def make_position_reader(cfg, get=None, post=None, environ=os.environ):
    get, post = get or requests.get, post or requests.post
    kind = cfg["source"]
    if kind == "csv":
        c = cfg["columns"]

        def read(voyage_dir, now):
            return read_position(cfg["path"].format(voyage_dir=voyage_dir), now, (c["time"], c["latitude"], c["longitude"]),
                                 cfg["time_format"], cfg["max_age_hours"])
        return read
    if kind == "fixed":
        return lambda voyage_dir, now: (now, float(cfg["latitude"]), float(cfg["longitude"]))
    if kind == "erddap":
        return _erddap_reader(cfg, get)
    return _influx_reader(cfg, post, environ)
