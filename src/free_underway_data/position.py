import bisect
import csv
import datetime as dt
import math
import os

import requests

from .errors import NoPosition, NothingToDo
from .net import HTTP_TIMEOUT, erddap_url, parse_erddap_csv


def validate_position(t, lat, lon):
    """(t, lat, lon) as floats, longitude wrapped into -180..180, or raise NoPosition. Every position source goes through this."""
    try:
        flat, flon = float(lat), float(lon)
    except (TypeError, ValueError):
        raise NoPosition(f'the position is not a pair of numbers: latitude {lat!r}, longitude {lon!r}')
    if not (math.isfinite(flat) and math.isfinite(flon)):
        raise NoPosition(f'the position is not a finite number: latitude {lat!r}, longitude {lon!r}')
    if abs(flat) > 90:
        raise NoPosition(f'latitude {flat} is outside -90 to 90')
    if abs(flon) > 360:
        raise NoPosition(f'longitude {flon} is outside -360 to 360')
    if flon > 180.0 or flon < -180.0:
        flon = ((flon + 180.0) % 360.0) - 180.0
    return t, flat, flon


def _cells(line):
    """One CSV line as a list of cells (a quoted comma is part of its cell); a line that is not valid CSV gives []."""
    try:
        return next(csv.reader([line]), [])
    except csv.Error:
        return []


def read_position(path, now, columns, time_format, max_age_hours=3.0):
    """Last valid (time, lat, lon) in the underway merger 1-minute CSV, or raise NoPosition.

    Only the tail of the file is read. The file is rebuilt in place every hour, so its last line may be cut off in the middle of
    a number: a line is used only if the file ends with a line break after it and it has as many cells as the header (cells are
    read as CSV, so a quoted comma is one cell). A header that ends in empty names (trailing commas) also accepts rows written
    without those trailing cells. A UTF-8 byte order mark at the start of the file is ignored."""
    try:
        with open(path, 'rb') as f:
            first = f.read(65536).decode('utf-8-sig', 'replace').splitlines()
            f.seek(0, os.SEEK_END)
            size = f.tell()
            start = max(size - 65536, 0)
            f.seek(start)
            text = f.read().decode('utf-8', 'replace')
    except FileNotFoundError:
        raise NothingToDo(f'cannot read {path}: it does not exist yet')
    except OSError as e:
        raise NoPosition(f'cannot read {path}: {e}')
    header = _cells(first[0].strip() if first else '')
    try:
        i_t, i_lat, i_lon = (header.index(c) for c in columns)
    except ValueError:
        raise NoPosition(f'{path}: columns {columns} not all in the header')
    empty_tail = 0
    while empty_tail < len(header) and header[len(header) - 1 - empty_tail] == '':
        empty_tail += 1
    complete = {len(header), len(header) - empty_tail}            # a row may leave off the trailing empty columns
    tail = text.splitlines()
    if tail and not text.endswith(('\n', '\r')):
        tail.pop()                      # the file does not end with a newline: the last line may be cut off
    if tail and start > 0:
        tail.pop(0)                     # the tail began in the middle of a line
    for line in reversed(tail):
        cells = _cells(line)
        if len(cells) not in complete:
            continue
        try:
            t = dt.datetime.strptime(cells[i_t], time_format).replace(tzinfo=dt.timezone.utc)
            _, lat, lon = validate_position(t, cells[i_lat], cells[i_lon])
        except (ValueError, NoPosition):
            continue
        age = (now - t).total_seconds() / 3600.0
        if age > max_age_hours:
            raise NoPosition(f'newest position in {path} is {age:.1f} h old (limit {max_age_hours} h)')
        return t, lat, lon
    raise NoPosition(f'no valid position in the tail of {path}')


def _iso(text):
    return dt.datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(dt.timezone.utc)


def _fresh(t, lat, lon, now, max_age_hours, where):
    age = (now - t).total_seconds() / 3600.0
    if age > max_age_hours:
        raise NoPosition(f"newest position from {where} is {age:.1f} h old (limit {max_age_hours} h)")
    return t, lat, lon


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
    """A function (voyage_dir, now) -> (time, lat, lon) for the configured source. Every source's answer is range-checked."""
    raw = _raw_reader(cfg, get or requests.get, post or requests.post, environ)

    def read(voyage_dir, now):
        t, lat, lon = raw(voyage_dir, now)
        return validate_position(t, lat, lon)
    return read


def _raw_reader(cfg, get, post, environ):
    kind = cfg["source"]
    if kind == "csv":
        c = cfg["columns"]

        def read(voyage_dir, now):
            return read_position(cfg["path"].format(voyage_dir=voyage_dir), now, (c["time"], c["latitude"], c["longitude"]),
                                 cfg["time_format"], cfg["max_age_hours"])
        return read
    if kind == "fixed":
        return lambda voyage_dir, now: (now, cfg["latitude"], cfg["longitude"])
    if kind == "erddap":
        return _erddap_reader(cfg, get)
    return _influx_reader(cfg, post, environ)


TRACK_COLUMNS = ("time_utc", "latitude", "longitude")


def read_track(path):
    """[(time, lat, lon)] sorted by time, from a track file: a CSV with the columns time_utc (2026-11-29T12:00:00Z), latitude and
    longitude. A row that is not a time and a valid position is left out."""
    try:
        f = open(path, newline="")
    except OSError as e:
        raise NoPosition(f"cannot read the track file {path}: {e.strerror or e}")
    with f:
        reader = csv.DictReader(f)
        missing = [c for c in TRACK_COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise NoPosition(f"{path}: the header must have the columns {', '.join(TRACK_COLUMNS)}; missing: {', '.join(missing)}")
        track, no_zone = [], 0
        for row in reader:
            try:
                when = dt.datetime.fromisoformat((row["time_utc"] or "").strip().replace("Z", "+00:00"))
                if when.tzinfo is None:       # a time with no zone would be read as this computer's local time: refuse it
                    no_zone += 1
                    continue
                track.append(validate_position(when.astimezone(dt.timezone.utc), row["latitude"], row["longitude"]))
            except (ValueError, TypeError, NoPosition):
                continue
        if no_zone:
            raise NoPosition(f"{path}: {no_zone} time(s) have no time zone. The times must be UTC and end in Z, like 2026-01-10T12:00:00Z")
    track.sort(key=lambda p: p[0])
    if not track:
        raise NoPosition(f"{path}: no usable position in the file")
    return track


def make_track_reader(path, tolerance_minutes=90):
    """A function (voyage_dir, now) -> (time, lat, lon): the fix in a track file nearest to `now`, within tolerance_minutes, for
    runs that sample the past. The time returned is the fix's own time. `reader.track` holds the whole track."""
    track = read_track(path)
    times = [p[0] for p in track]

    def read(voyage_dir, now):
        i = bisect.bisect_left(times, now)
        near = [track[j] for j in (i - 1, i) if 0 <= j < len(track)]
        best = min(near, key=lambda p: abs((p[0] - now).total_seconds()))
        gap = abs((best[0] - now).total_seconds()) / 60.0
        if gap > tolerance_minutes:
            raise NoPosition(f"no position in {os.path.basename(path)} within {tolerance_minutes} min of {now:%Y-%m-%d %H:%M}Z "
                             f"(the nearest is {gap:.0f} min away)")
        return best
    read.track = track
    return read
