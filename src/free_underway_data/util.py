import datetime as dt
import math

import numpy as np

from .errors import ProductError


EARTH_RADIUS_KM = 6371.0088

def parse_time(text):
    return dt.datetime.strptime(text, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)


def haversine_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def fnum(v, digits=4):
    """Float formatted for a CSV field; None and NaN are empty."""
    if v is None:
        return ''
    v = float(v)
    if not math.isfinite(v):
        return ''
    s = f'{v:.{digits}f}'
    return s.rstrip('0').rstrip('.') if '.' in s else s


def age_days(now, valid):
    return (now - valid).total_seconds() / 86400.0


def box_stats(rows, value_col, lat, lon):
    """(nearest-cell value, box mean, valid fraction) over ERDDAP rows with latitude/longitude columns."""
    best, best_d = None, None
    vals = []
    for r in rows:
        v = r.get(value_col)
        fv = float(v) if v is not None else None
        if fv is not None and math.isfinite(fv):
            vals.append(fv)
        d = (float(r['latitude']) - lat) ** 2 + (float(r['longitude']) - lon) ** 2
        if best_d is None or d < best_d:
            best, best_d = fv, d
    if not rows:
        raise ProductError('no cells returned')
    nearest = best if (best is not None and math.isfinite(best)) else None
    mean = float(np.mean(vals)) if vals else None
    return nearest, mean, len(vals) / len(rows)


class Rows(list):
    """Dict rows from a CSV; `.malformed` counts the rows left out because their cell count differs from the header's."""
    malformed = 0


def read_csv_rows(f, into=None):
    """The dict rows of an open CSV file, leaving out a row with too few or too many cells (a half-written line).

    `csv.DictReader` marks a short row with None values and a long one with a None key. The count is added to `into.malformed`."""
    import csv
    into = Rows() if into is None else into
    for row in csv.DictReader(f):
        if None in row or None in row.values():
            into.malformed += 1
        else:
            into.append(row)
    return into
