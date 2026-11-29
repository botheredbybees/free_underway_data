import datetime as dt

from ..errors import ProductError
from ..net import erddap_url, erddap_value, parse_erddap_csv
from ..util import fnum, haversine_km, parse_time
from .argo import search_box


OSMC = 'https://osmc.noaa.gov/erddap'
OSMC_DATASET = 'OSMC_flattened'
DRIFTER_RADIUS_KM = 500.0
DRIFTER_HOURS = 12                 # look back this far each run: the 3-hourly runs overlap, so one missed run loses nothing
DRIFTER_TRACK_HOURS = 48           # a drifter's recent track, to tell a real fix from a position jump
DRIFTER_MAX_SPEED_KM_H = 15.0      # a drifter does not move faster than this (about 4 m/s)
DRIFTER_MAX_TRACKS = 20            # drifters checked per run
DRIFTER_SEEN_KEEP = 3000
SST_RANGE_DEGC = (-2.5, 40.0)
SLP_RANGE_HPA = (850.0, 1090.0)
DRIFTER_COLUMNS = ['first_seen_utc', 'ship_time_utc', 'ship_latitude', 'ship_longitude', 'platform_code', 'obs_time_utc',
                   'obs_age_hours', 'latitude', 'longitude', 'distance_km', 'observation_depth_m', 'sst_degC', 'slp_hPa',
                   'country', 'source']
DRIFTER_FIELDS = 'platform_code,platform_type,country,time,latitude,longitude,observation_depth,sst,slp'


def osmc_rows(net, query):
    """Rows of an OSMC ERDDAP answer. ERDDAP answers 404 when nothing matches: that is an empty list, not an error."""
    try:
        return parse_erddap_csv(net.get(erddap_url(OSMC, OSMC_DATASET, 'tabledap', query)).text)[2]
    except ProductError as e:
        if 'HTTP 404' in str(e):
            return []
        raise


def drifter_fixes_in_range(now, lat, lon, net, radius_km=DRIFTER_RADIUS_KM, hours=DRIFTER_HOURS, until=None):
    """Drifter observations of the last `hours` within radius_km of the position: the OSMC rows plus distance_km, nearest first."""
    lat_lo, lat_hi, lon_ranges = search_box(lat, lon, radius_km)
    since = (now - dt.timedelta(hours=hours)).strftime('%Y-%m-%dT%H:%M:%SZ')
    upto = f'&time<={until:%Y-%m-%dT%H:%M:%SZ}' if until else ''      # only when sampling the past
    found = {}
    for lo, hi in lon_ranges:
        q = (f'{DRIFTER_FIELDS}&platform_type="DRIFTING BUOYS"&time>={since}{upto}'
             f'&latitude>={lat_lo:.3f}&latitude<={lat_hi:.3f}&longitude>={lo:.3f}&longitude<={hi:.3f}')
        for r in osmc_rows(net, q):
            try:
                flat, flon = float(r['latitude']), float(r['longitude'])
                parse_time(r['time'])
            except (TypeError, ValueError):
                continue
            if not r.get('platform_code') or not -90 <= flat <= 90:
                continue
            d = haversine_km(lat, lon, flat, flon)
            if d <= radius_km:
                found[(r['platform_code'], r['time'])] = dict(r, distance_km=d)
    return sorted(found.values(), key=lambda r: (r['distance_km'], r['platform_code'], r['time']))


def drifter_track(platform, now, net, hours=DRIFTER_TRACK_HOURS, until=None):
    """[(time, lat, lon)] of one drifter's observations in the last `hours`, oldest first."""
    since = (now - dt.timedelta(hours=hours)).strftime('%Y-%m-%dT%H:%M:%SZ')
    upto = f'&time<={until:%Y-%m-%dT%H:%M:%SZ}' if until else ''
    rows = osmc_rows(net, f'platform_code,time,latitude,longitude&platform_type="DRIFTING BUOYS"&platform_code="{erddap_value(platform)}"'
                          f'&time>={since}{upto}')
    track = []
    for r in rows:
        try:
            track.append((parse_time(r['time']), float(r['latitude']), float(r['longitude'])))
        except (TypeError, ValueError):
            continue
    return sorted(track)


def position_is_consistent(when, lat, lon, track, max_kmh=DRIFTER_MAX_SPEED_KM_H, neighbours=4):
    """False for a fix that would have needed more than max_kmh to get from (and to) most of the drifter's other fixes in its
    track (a bad position, such as one far from the rest of the track). A fix with no neighbours cannot be checked and passes."""
    others = sorted((t for t in track if t[0] != when), key=lambda t: abs((t[0] - when).total_seconds()))[:neighbours]
    if not others:
        return True
    ok = 0
    for t, tlat, tlon in others:
        hours = max(abs((t - when).total_seconds()) / 3600.0, 0.25)
        if haversine_km(lat, lon, tlat, tlon) / hours <= max_kmh:
            ok += 1
    return ok * 2 >= len(others)


def in_range(value, bounds):
    return value is not None and bounds[0] <= value <= bounds[1]


def fetch_drifters(now, pos, net, state=None, options=None, as_of=False, **_):
    # as_of: the hours between two samples when sampling the past (0 or False for a live run)
    """Surface drifters (NOAA OSMC, GTS data) within DRIFTER_RADIUS_KM, one row per observation first seen in range. Most runs
    write nothing: there is often no drifter in range. A position that jumps away from the drifter's own track is dropped, and a
    temperature or pressure outside a sane range is left empty. No QC flags exist in this feed."""
    state = state if state is not None else {}
    seen = state.setdefault('drifter_seen', [])
    seen_set = set(seen)
    # sampling the past: only observations up to the sample time, over the hours since the last sample (a daily sample must not
    # miss the other half of the day); a live run's call is not changed
    past = {'hours': max(DRIFTER_HOURS, as_of), 'until': now} if as_of else {}
    fixes = drifter_fixes_in_range(now, pos[1], pos[2], net, radius_km=(options or {}).get('radius_km', DRIFTER_RADIUS_KM), **past)
    new = [f for f in fixes if f"{f['platform_code']}:{f['time']}" not in seen_set]
    out, newly_seen = [], []          # the state changes only after every fix was handled: a failed run loses nothing
    dropped = 0
    tracks = {}
    for f in new:
        code = f['platform_code']
        if code not in tracks:
            if len(tracks) >= (DRIFTER_MAX_TRACKS if not as_of else 1000):
                continue                                  # the rest are looked at in the next run
            try:
                tracks[code] = drifter_track(code, now, net, **({'until': now} if as_of else {}))
            except ProductError:
                if as_of:
                    raise                              # the sample is not finished: it is tried again, not skipped
                tracks[code] = None                       # cannot check this drifter now: try again next run
        if tracks[code] is None:
            continue
        when, flat, flon = parse_time(f['time']), float(f['latitude']), float(f['longitude'])
        if not position_is_consistent(when, flat, flon, tracks[code]):
            dropped += 1
            continue
        sst = float(f['sst']) if f.get('sst') not in (None, '') else None
        slp = float(f['slp']) if f.get('slp') not in (None, '') else None
        row = {'first_seen_utc': now.strftime('%Y-%m-%dT%H:%M:%SZ'), 'ship_time_utc': pos[0].strftime('%Y-%m-%dT%H:%M:%SZ'),
               'ship_latitude': fnum(pos[1], 5), 'ship_longitude': fnum(pos[2], 5), 'platform_code': code,
               'obs_time_utc': f['time'], 'obs_age_hours': fnum((now - when).total_seconds() / 3600.0, 1),
               'latitude': fnum(flat, 5), 'longitude': fnum(flon, 5), 'distance_km': fnum(f['distance_km'], 1),
               'observation_depth_m': fnum(f.get('observation_depth'), 1),
               'sst_degC': fnum(sst, 2) if in_range(sst, SST_RANGE_DEGC) else '',
               'slp_hPa': fnum(slp, 1) if in_range(slp, SLP_RANGE_HPA) else '',
               'country': (f.get('country') or '').strip(), 'source': f'NOAA OSMC ERDDAP {OSMC_DATASET} (GTS drifting buoys)'}
        out.append(('drifters', DRIFTER_COLUMNS, row))
        newly_seen.append(f"{code}:{f['time']}")
    seen.extend(newly_seen)
    del seen[:-DRIFTER_SEEN_KEEP]
    state['drifter_last_in_range'] = len({f['platform_code'] for f in fixes})
    state['drifter_last_new'] = len(out)
    if dropped:
        state.setdefault('notes', {})['drifters'] = f'{dropped} observation(s) dropped: position jumps away from the drifter\'s own track'
    return out


# --- Copernicus Marine (needs the copernicusmarine package, Python 3.10+, and the account in .env) ----------------------
