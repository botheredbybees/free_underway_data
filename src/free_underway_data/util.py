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
