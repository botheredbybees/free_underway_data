import datetime as dt
import math

from ..errors import ProductError
from ..net import erddap_url, erddap_value, parse_erddap_csv
from ..util import EARTH_RADIUS_KM, age_days, fnum, haversine_km, parse_time


IFREMER = 'https://erddap.ifremer.fr/erddap'
ARGO_RADIUS_KM = 300.0
ARGO_DAYS = 10
ARGO_MAX_NEW_PER_RUN = 40
ARGO_SEEN_KEEP = 5000
NEAR_SURFACE_DBAR = 15
ARGO_CORE_DATASET = 'ArgoFloats'
ARGO_BGC_DATASET = 'ArgoFloats-synthetic-BGC'
# Platform types seen in recent Argo profiles. A type outside this list is noted in the job's status so the list can be extended.
KNOWN_ARGO_PLATFORM_TYPES = frozenset([
    'ALTO', 'APEX', 'APEX_D', 'ARVOR', 'ARVOR2', 'ARVOR_C', 'ARVOR_D', 'HM2000', 'NAVIS_A', 'NAVIS_EBR', 'NINJA_D',
    'PROVOR', 'PROVOR_III', 'PROVOR_V', 'PROVOR_V_JUMBO', 'S2A', 'SOLO', 'SOLO_BGC', 'SOLO_BGC_MRV', 'SOLO_D',
    'SOLO_D_MRV', 'SOLO_II', 'XUANWU'])

ARGO_COMMON = ['first_seen_utc', 'ship_time_utc', 'ship_latitude', 'ship_longitude', 'platform_number', 'cycle_number',
               'profile_time_utc', 'profile_age_days', 'profile_latitude', 'profile_longitude', 'distance_km',
               'platform_type', 'wmo_inst_type']
ARGO_COLUMNS = ARGO_COMMON + ['data_mode', 'pres_dbar', 'temp_degC', 'temp_qc', 'psal_psu', 'psal_qc', 'source']
# Biogeochemical sensors: (ERDDAP variable, value column, QC column, digits, the units ERDDAP must report for it)
ARGO_BGC_VARS = [
    ('doxy', 'doxy_umol_kg', 'doxy_qc', 2, 'micromole/kg'),
    ('nitrate', 'nitrate_umol_kg', 'nitrate_qc', 2, 'micromole/kg'),
    ('ph_in_situ_total', 'ph_total', 'ph_qc', 4, 'dimensionless'),
    ('chla', 'chla_mg_m3', 'chla_qc', 4, 'mg/m3'),
    ('bbp700', 'bbp700_per_m', 'bbp700_qc', 7, 'm-1'),
    ('downwelling_par', 'downwelling_par_umol_quanta_m2_s', 'par_qc', 3, 'microMoleQuanta/m^2/sec'),
]
ARGO_BGC_COLUMNS = (ARGO_COMMON + ['pres_dbar', 'temp_degC', 'temp_qc', 'psal_psu', 'psal_qc']
                    + [c for v in ARGO_BGC_VARS for c in (v[1], v[2])] + ['source'])
# The adjusted value and flag of each sensor (ERDDAP variables <name>_adjusted and <name>_adjusted_qc): (ERDDAP variable, value
# column, flag column, digits). For the InfluxDB point only, so they are not in ARGO_BGC_COLUMNS or ARGO_BGC_LEVEL_COLUMNS and
# the CSV files do not change.
ARGO_BGC_ADJUSTED = [
    ('doxy', 'doxy_adjusted_umol_kg', 'doxy_adjusted_qc', 2),
    ('nitrate', 'nitrate_adjusted_umol_kg', 'nitrate_adjusted_qc', 2),
    ('ph_in_situ_total', 'ph_adjusted_total', 'ph_adjusted_qc', 4),
    ('chla', 'chla_adjusted_mg_m3', 'chla_adjusted_qc', 4),
    ('bbp700', 'bbp700_adjusted_per_m', 'bbp700_adjusted_qc', 7),
    ('downwelling_par', 'downwelling_par_adjusted_umol_quanta_m2_s', 'par_adjusted_qc', 3),
]


def longitude_ranges(lon, dlon):
    """One or two (lo, hi) longitude ranges in -180..180 for a box that may cross the dateline."""
    lo, hi = lon - dlon, lon + dlon
    if dlon >= 180:
        return [(-180.0, 180.0)]
    if lo < -180:
        return [(lo + 360.0, 180.0), (-180.0, hi)]
    if hi > 180:
        return [(lo, 180.0), (-180.0, hi - 360.0)]
    return [(lo, hi)]


POLAR_BOX_DEG = 89.5       # a search circle that reaches this latitude is searched over all longitudes
EXACT_BOX_FROM_DEG = 70.0  # from this latitude the longitude half-width is the exact one (the simple one is too narrow there)
BOX_PAD_DEG = 0.001        # the query writes 3 decimals; a record exactly at the radius must not be rounded out of the box


def search_box(lat, lon, radius_km):
    """(latitude low, latitude high, [(longitude low, longitude high), ...]) of the box that holds the circle round the position.

    Below 70 degrees the longitude half-width is radius / (111.2 cos latitude). From 70 degrees it is the exact half-width of a
    circle on a sphere, asin(sin(radius / R) / cos(latitude)), which the simple formula underestimates (it misses records inside the
    radius at 80 and 85 degrees). When the circle reaches 89.5 degrees, or cos(latitude) is tiny, it holds or nearly holds the pole
    and every longitude is searched (the latitude range still gets the exact half-width and the pad); the great-circle distance
    filter that follows keeps only what is inside the radius."""
    dlat = radius_km / 111.2
    cos_lat = math.cos(math.radians(lat))
    if abs(lat) + dlat >= POLAR_BOX_DEG or cos_lat < 1e-3:
        dlat = max(dlat, math.degrees(radius_km / EARTH_RADIUS_KM)) + BOX_PAD_DEG
        return max(lat - dlat, -90.0), min(lat + dlat, 90.0), [(-180.0, 180.0)]
    if abs(lat) >= EXACT_BOX_FROM_DEG:
        angle = radius_km / EARTH_RADIUS_KM
        dlat = max(dlat, math.degrees(angle)) + BOX_PAD_DEG
        dlon = math.degrees(math.asin(min(1.0, math.sin(angle) / cos_lat))) + BOX_PAD_DEG
        return lat - dlat, lat + dlat, longitude_ranges(lon, dlon)
    dlon = min(180.0, radius_km / (111.2 * max(cos_lat, 0.05)))
    return lat - dlat, lat + dlat, longitude_ranges(lon, dlon)


def argo_profiles_in_range(now, lat, lon, net, radius_km=ARGO_RADIUS_KM, days=ARGO_DAYS, dataset=ARGO_CORE_DATASET, until=None):
    """Profiles within radius_km of the position in the last days: [{platform_number, cycle_number, time, ..., distance_km}]."""
    lat_lo, lat_hi, lon_ranges = search_box(lat, lon, radius_km)
    since = (now - dt.timedelta(days=days)).strftime('%Y-%m-%dT%H:%M:%SZ')
    upto = f'&time<={until:%Y-%m-%dT%H:%M:%SZ}' if until else ''      # only when sampling the past: profiles after that time do not exist yet
    fields = 'platform_number,cycle_number,time,latitude,longitude,platform_type,wmo_inst_type'
    if dataset == ARGO_CORE_DATASET:
        fields += ',data_mode'                      # the synthetic BGC dataset has no data_mode
    found = {}
    for lo, hi in lon_ranges:
        q = (f'{fields}&time>={since}{upto}'
             f'&latitude>={lat_lo:.3f}&latitude<={lat_hi:.3f}&longitude>={lo:.3f}&longitude<={hi:.3f}&distinct()')
        try:
            _, _, rows = parse_erddap_csv(net.get(erddap_url(IFREMER, dataset, 'tabledap', q)).text)
        except ProductError as e:
            if 'HTTP 404' in str(e):      # ERDDAP: no profile in the box
                continue
            raise
        for r in rows:
            if None in (r['platform_number'], r['cycle_number'], r['time'], r['latitude'], r['longitude']):
                continue
            d = haversine_km(lat, lon, float(r['latitude']), float(r['longitude']))
            if d <= radius_km:
                found[(r['platform_number'], r['cycle_number'])] = dict(r, distance_km=d)
    return sorted(found.values(), key=lambda r: (r['distance_km'], r['platform_number']))


ARGO_CORE_LEVEL_FIELDS = ['pres', 'pres_qc', 'temp', 'temp_qc', 'psal', 'psal_qc', 'pres_adjusted', 'pres_adjusted_qc',
                          'temp_adjusted', 'temp_adjusted_qc', 'psal_adjusted', 'psal_adjusted_qc', 'data_mode']
ARGO_LEVEL_COLUMNS = ['platform_number', 'cycle_number', 'profile_time_utc', 'data_mode', 'pres_dbar', 'pres_qc', 'temp_degC',
                      'temp_qc', 'psal_psu', 'psal_qc', 'pres_adjusted_dbar', 'pres_adjusted_qc', 'temp_adjusted_degC',
                      'temp_adjusted_qc', 'psal_adjusted_psu', 'psal_adjusted_qc']
ARGO_BGC_LEVEL_FIELDS = (['pres', 'pres_qc', 'temp', 'temp_qc', 'psal', 'psal_qc']
                         + [x for v in ARGO_BGC_VARS for x in (v[0], v[0] + '_qc')]
                         # asked for the InfluxDB point only; not written to the levels file
                         + ['temp_adjusted', 'temp_adjusted_qc', 'psal_adjusted', 'psal_adjusted_qc']
                         + [x for v in ARGO_BGC_VARS for x in (v[0] + '_adjusted', v[0] + '_adjusted_qc')])
ARGO_BGC_LEVEL_COLUMNS = (['platform_number', 'cycle_number', 'profile_time_utc', 'pres_dbar', 'pres_qc', 'temp_degC',
                           'temp_qc', 'psal_psu', 'psal_qc'] + [c for v in ARGO_BGC_VARS for c in (v[1], v[2])])
ARGO_BGC_MAX_NEW_PER_RUN = 15          # BGC profiles have many more levels and variables


def argo_levels(platform, cycle, net, dataset=ARGO_CORE_DATASET, fields=None, max_pres=None):
    """One profile's levels, shallowest first, as ERDDAP rows (all levels unless max_pres is given) and the units."""
    fields = fields or ['pres', 'temp', 'temp_qc', 'psal', 'psal_qc']
    q = f'{",".join(fields)}&platform_number="{erddap_value(platform)}"&cycle_number={erddap_value(cycle)}'
    if max_pres is not None:
        q += f'&pres<={max_pres}'
    q += '&orderBy("pres")'
    try:
        _, units, rows = parse_erddap_csv(net.get(erddap_url(IFREMER, dataset, 'tabledap', q)).text)
    except ProductError as e:
        if 'HTTP 404' in str(e):
            return [], {}
        raise
    return rows, units


def shallowest_with(rows, variable, max_pres=NEAR_SURFACE_DBAR):
    """The shallowest level that has a value for the variable, if it is within max_pres."""
    for r in rows:                         # rows come shallowest first
        if r.get(variable) is not None:
            if max_pres is not None and r.get('pres') is not None and float(r['pres']) > max_pres:
                return None
            return r
    return None


def argo_adjusted_fields(level):
    """The float's adjusted temperature and salinity (and their quality flags) at the summary row's level, for the InfluxDB point.
    Empty for a real-time-mode float. Kept out of ARGO_COLUMNS on purpose: the CSV record does not change; the same values are
    in the levels file."""
    return {'temp_adjusted_degC': fnum(level.get('temp_adjusted'), 3), 'temp_adjusted_qc': (level.get('temp_adjusted_qc') or '').strip(),
            'psal_adjusted_psu': fnum(level.get('psal_adjusted'), 3), 'psal_adjusted_qc': (level.get('psal_adjusted_qc') or '').strip()}


def argo_row_common(now, pos, p):
    valid = parse_time(p['time'])
    return {'first_seen_utc': now.strftime('%Y-%m-%dT%H:%M:%SZ'),
            'ship_time_utc': pos[0].strftime('%Y-%m-%dT%H:%M:%SZ'),
            'ship_latitude': fnum(pos[1], 5), 'ship_longitude': fnum(pos[2], 5),
            'platform_number': p['platform_number'], 'cycle_number': p['cycle_number'],
            'profile_time_utc': p['time'], 'profile_age_days': fnum(age_days(now, valid), 2),
            'profile_latitude': fnum(float(p['latitude']), 5), 'profile_longitude': fnum(float(p['longitude']), 5),
            'distance_km': fnum(p['distance_km'], 1), 'platform_type': p.get('platform_type') or '',
            'wmo_inst_type': p.get('wmo_inst_type') or ''}


def note_platform_types(state, name, profiles):
    """Record the float models seen; a model that is not in the catalogue suite is noted in the run's status line."""
    seen = set(state.setdefault('argo_platform_types_seen', []))
    new = sorted({p.get('platform_type') for p in profiles if p.get('platform_type')} - KNOWN_ARGO_PLATFORM_TYPES - seen)
    if new:
        state['argo_platform_types_seen'] = sorted(seen | set(new))
        state.setdefault('notes', {})[name] = 'new Argo platform type not in the known list: ' + ', '.join(new)


def argo_level_rows(p, rows, columns, mapping):
    """One CSV row per level of a profile. mapping: {column: (ERDDAP field, digits or None for text)}."""
    out = []
    for r in rows:
        row = {'platform_number': p['platform_number'], 'cycle_number': p['cycle_number'], 'profile_time_utc': p['time']}
        for col, (field, digits) in mapping.items():
            v = r.get(field)
            row[col] = (v or '').strip() if digits is None else fnum(v, digits)
        out.append(row)
    return out


ARGO_CORE_LEVEL_MAP = {
    'data_mode': ('data_mode', None), 'pres_dbar': ('pres', 2), 'pres_qc': ('pres_qc', None), 'temp_degC': ('temp', 4),
    'temp_qc': ('temp_qc', None), 'psal_psu': ('psal', 4), 'psal_qc': ('psal_qc', None),
    'pres_adjusted_dbar': ('pres_adjusted', 2), 'pres_adjusted_qc': ('pres_adjusted_qc', None),
    'temp_adjusted_degC': ('temp_adjusted', 4), 'temp_adjusted_qc': ('temp_adjusted_qc', None),
    'psal_adjusted_psu': ('psal_adjusted', 4), 'psal_adjusted_qc': ('psal_adjusted_qc', None)}
ARGO_BGC_LEVEL_MAP = dict(
    [('pres_dbar', ('pres', 2)), ('pres_qc', ('pres_qc', None)), ('temp_degC', ('temp', 4)), ('temp_qc', ('temp_qc', None)),
     ('psal_psu', ('psal', 4)), ('psal_qc', ('psal_qc', None))]
    + [(v[1], (v[0], v[3])) for v in ARGO_BGC_VARS] + [(v[2], (v[0] + '_qc', None)) for v in ARGO_BGC_VARS])


def fetch_argo(now, pos, net, state=None, options=None, as_of=False, **_):
    """Core Argo profiles in range: a summary row per profile (shallowest temperature and salinity) and every level."""
    state = state if state is not None else {}
    seen = state.setdefault('argo_seen', [])
    seen_set = set(seen)
    profiles = argo_profiles_in_range(now, pos[1], pos[2], net, radius_km=(options or {}).get('radius_km', ARGO_RADIUS_KM),
                                      days=(options or {}).get('days', ARGO_DAYS), **({'until': now} if as_of else {}))
    note_platform_types(state, 'argo', profiles)
    new = [p for p in profiles if f"{p['platform_number']}:{p['cycle_number']}" not in seen_set]
    out, newly_seen = [], []          # the state changes only after every profile worked: a failed run loses nothing
    for p in new[:ARGO_MAX_NEW_PER_RUN]:
        rows, _units = argo_levels(p['platform_number'], p['cycle_number'], net, ARGO_CORE_DATASET, ARGO_CORE_LEVEL_FIELDS)
        level = shallowest_with(rows, 'temp') or {}
        row = argo_row_common(now, pos, p)
        row.update({'data_mode': p.get('data_mode') or '', 'pres_dbar': fnum(level.get('pres'), 1),
                    'temp_degC': fnum(level.get('temp'), 3), 'temp_qc': (level.get('temp_qc') or '').strip(),
                    'psal_psu': fnum(level.get('psal'), 3), 'psal_qc': (level.get('psal_qc') or '').strip(),
                    'source': f'Argo GDAC via Ifremer ERDDAP {ARGO_CORE_DATASET}'})
        row.update(argo_adjusted_fields(level))        # for the InfluxDB point only: not in ARGO_COLUMNS, so the CSV is unchanged
        out.append(('argo', ARGO_COLUMNS, row))
        out.extend(('argo_levels', ARGO_LEVEL_COLUMNS, lr) for lr in argo_level_rows(p, rows, ARGO_LEVEL_COLUMNS, ARGO_CORE_LEVEL_MAP))
        newly_seen.append(f"{p['platform_number']}:{p['cycle_number']}")
    seen.extend(newly_seen)
    del seen[:-ARGO_SEEN_KEEP]
    state['argo_last_in_range'] = len(profiles)
    state['argo_last_new'] = len(new[:ARGO_MAX_NEW_PER_RUN])
    return out


def fetch_argo_bgc(now, pos, net, state=None, options=None, as_of=False, **_):
    """Biogeochemical floats: a summary row per profile (each sensor's shallowest valid value in the top NEAR_SURFACE_DBAR,
    with its QC flag) and every level of the profile."""
    state = state if state is not None else {}
    seen = state.setdefault('argo_bgc_seen', [])
    seen_set = set(seen)
    profiles = argo_profiles_in_range(now, pos[1], pos[2], net, radius_km=(options or {}).get('radius_km', ARGO_RADIUS_KM),
                                      days=(options or {}).get('days', ARGO_DAYS), dataset=ARGO_BGC_DATASET,
                                      **({'until': now} if as_of else {}))
    note_platform_types(state, 'argo_bgc', profiles)
    new = [p for p in profiles if f"{p['platform_number']}:{p['cycle_number']}" not in seen_set]
    out, newly_seen = [], []
    for p in new[:ARGO_BGC_MAX_NEW_PER_RUN]:
        rows, units = argo_levels(p['platform_number'], p['cycle_number'], net, ARGO_BGC_DATASET, ARGO_BGC_LEVEL_FIELDS)
        for name, _col, _qc, _digits, expected in ARGO_BGC_VARS:
            if rows and units.get(name) not in (None, expected):
                raise ProductError(f"Argo BGC {name} units are {units.get(name)!r}, expected {expected!r}")
        level = shallowest_with(rows, 'temp') or {}
        row = argo_row_common(now, pos, p)
        row.update({'pres_dbar': fnum(level.get('pres'), 1), 'temp_degC': fnum(level.get('temp'), 3),
                    'temp_qc': (level.get('temp_qc') or '').strip(), 'psal_psu': fnum(level.get('psal'), 3),
                    'psal_qc': (level.get('psal_qc') or '').strip(),
                    'source': f'Argo GDAC via Ifremer ERDDAP {ARGO_BGC_DATASET}'})
        for name, col, qccol, digits, _expected in ARGO_BGC_VARS:
            r = shallowest_with(rows, name) or {}
            row[col] = fnum(r.get(name), digits)
            row[qccol] = (r.get(name + '_qc') or '').strip()
        row.update(argo_adjusted_fields(level))        # InfluxDB only: not in ARGO_BGC_COLUMNS, so the CSV is unchanged
        for name, col, qccol, digits in ARGO_BGC_ADJUSTED:
            r = shallowest_with(rows, name) or {}       # the same level as the sensor's raw value
            row[col] = fnum(r.get(name + '_adjusted'), digits)
            row[qccol] = (r.get(name + '_adjusted_qc') or '').strip()
        out.append(('argo_bgc', ARGO_BGC_COLUMNS, row))
        out.extend(('argo_bgc_levels', ARGO_BGC_LEVEL_COLUMNS, lr)
                   for lr in argo_level_rows(p, rows, ARGO_BGC_LEVEL_COLUMNS, ARGO_BGC_LEVEL_MAP))
        newly_seen.append(f"{p['platform_number']}:{p['cycle_number']}")
    seen.extend(newly_seen)
    del seen[:-ARGO_SEEN_KEEP]
    state['argo_bgc_last_in_range'] = len(profiles)
    state['argo_bgc_last_new'] = len(new[:ARGO_BGC_MAX_NEW_PER_RUN])
    return out


# --- Surface drifters: NOAA OSMC ---------------------------------------------------------------------------
