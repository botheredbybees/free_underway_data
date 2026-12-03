import datetime as dt
import math
import os
import sys

from ..common import COMMON, common_fields, day_bounds, empty_day_row
from ..errors import ProductError
from ..util import age_days, fnum


CMEMS_WINDOW_DAYS = 6
DAILY_LATENCY = dt.timedelta(days=1)     # sampling the past: the daily datasets are used once a day old
def cmems_open(dataset_id, variables, lat, lon, now, days=CMEMS_WINDOW_DAYS, hours=None, box=0.3):
    """Lazy xarray dataset around the ship from the Copernicus Marine toolbox (only the chunks used are downloaded)."""
    try:
        import copernicusmarine as cm
    except ImportError as e:
        raise ProductError(f'copernicusmarine is not installed in this Python ({sys.version.split()[0]}): {e}')
    if not (os.environ.get('COPERNICUSMARINE_SERVICE_USERNAME') and os.environ.get('COPERNICUSMARINE_SERVICE_PASSWORD')):
        raise ProductError('COPERNICUSMARINE_SERVICE_USERNAME/PASSWORD are not set')
    start = now - (dt.timedelta(hours=hours) if hours else dt.timedelta(days=days))
    naive = lambda t: t.astimezone(dt.timezone.utc).replace(tzinfo=None).strftime('%Y-%m-%dT%H:%M:%S')
    try:
        return cm.open_dataset(dataset_id=dataset_id, variables=variables,
                               minimum_longitude=lon - box, maximum_longitude=lon + box,
                               minimum_latitude=lat - box, maximum_latitude=lat + box,
                               start_datetime=naive(start), end_datetime=naive(now))
    except Exception as e:
        raise ProductError(f'{dataset_id}: {type(e).__name__}: {str(e)[:200]}')


def cmems_latest_point(ds, variables, lat, lon):
    """(valid time, {variable: value or None}, {variable: units}) at the nearest cell, from the newest time that has a value.

    If no time in the window has a value there (the nearest cell is land, as in a port, or ice) the newest time of the window
    is returned with every value None, so the row says 'no value' like the other products do. A window with no time steps at
    all means the dataset is stale or the request was wrong, and is an error."""
    pt = ds.sel(latitude=lat, longitude=lon, method='nearest').load()
    times = pt['time'].values
    if len(times) == 0:
        raise ProductError('no time steps in the time window')
    units = {v: str(pt[v].attrs.get('units', '')) for v in variables}

    def when(i):
        return dt.datetime.fromtimestamp(float(times[i].astype('datetime64[s]').astype('int64')), dt.timezone.utc)

    for i in range(len(times) - 1, -1, -1):
        vals = {}
        for v in variables:
            x = float(pt[v].isel(time=i).values)
            vals[v] = x if math.isfinite(x) else None
        if any(x is not None for x in vals.values()):
            return when(i), vals, units
    return when(len(times) - 1), {v: None for v in variables}, units


def cmems_day(open_fn, dataset_id, variables, pos, now, state, name, source, columns):
    """The field valid on the UTC day of `now` (`history --valid-on-day`): (valid time, values, units), or the empty row
    [(name, columns, row)] when the dataset has no time step stamped on that day. No other day is used instead."""
    _, last = day_bounds(now)
    ds = open_fn(dataset_id, variables, pos[1], pos[2], last, hours=24)
    try:
        valid, vals, units = cmems_latest_point(ds, variables, pos[1], pos[2])
    except ProductError as e:
        if 'no time steps' not in str(e):
            raise
        valid = None
    if valid is None or valid.strftime('%Y-%m-%d') != now.strftime('%Y-%m-%d'):
        return [(name, columns, empty_day_row(name, now, pos, source, state, columns))]
    return valid, vals, units


def cmems_row(now, pos, valid, extra, source):
    row = common_fields(now, pos)
    row.update({'product_valid_time_utc': valid.strftime('%Y-%m-%dT%H:%M:%SZ'),
                'product_age_days': fnum(age_days(now, valid), 2)})
    row.update(extra)
    row['source'] = source
    return row


CURRENTS_DATASET = 'cmems_obs-sl_glo_phy-ssh_nrt_allsat-l4-duacs-0.125deg_P1D'
CURRENTS_COLUMNS = COMMON + ['product_valid_time_utc', 'product_age_days', 'adt_m', 'sla_m', 'ugos_m_s', 'vgos_m_s',
                             'geostrophic_speed_m_s', 'geostrophic_direction_to_deg', 'source']


def fetch_currents_sea_level(now, pos, net, open_fn=None, as_of=False, valid_on_day=False, state=None, **_):
    open_fn = open_fn or cmems_open
    variables = ['adt', 'sla', 'ugos', 'vgos']
    if valid_on_day:
        got = cmems_day(open_fn, CURRENTS_DATASET, variables, pos, now, state, 'currents_sea_level',
                        f'Copernicus Marine {CURRENTS_DATASET}', CURRENTS_COLUMNS)
        if isinstance(got, list):
            return got
        valid, v, _units = got
    else:
        ds = open_fn(CURRENTS_DATASET, variables, pos[1], pos[2], now - DAILY_LATENCY if as_of else now)
        valid, v, _units = cmems_latest_point(ds, variables, pos[1], pos[2])
    u, w = v['ugos'], v['vgos']
    speed = math.hypot(u, w) if u is not None and w is not None else None
    direction = (math.degrees(math.atan2(u, w)) % 360.0) if speed else None     # direction the water flows towards
    extra = {'adt_m': fnum(v['adt'], 3), 'sla_m': fnum(v['sla'], 3), 'ugos_m_s': fnum(u, 3), 'vgos_m_s': fnum(w, 3),
             'geostrophic_speed_m_s': fnum(speed, 3), 'geostrophic_direction_to_deg': fnum(direction, 0)}
    return [('currents_sea_level', CURRENTS_COLUMNS,
             cmems_row(now, pos, valid, extra, f'Copernicus Marine {CURRENTS_DATASET}'))]


WAVES_DATASET = 'cmems_mod_glo_wav_anfc_0.083deg_PT3H-i'
WAVES_COLUMNS = COMMON + ['product_valid_time_utc', 'product_age_days', 'sig_wave_height_m', 'mean_wave_direction_from_deg',
                          'source']


def fetch_waves(now, pos, net, open_fn=None, **_):
    open_fn = open_fn or cmems_open
    variables = ['VHM0', 'VMDR']
    ds = open_fn(WAVES_DATASET, variables, pos[1], pos[2], now, hours=12)
    valid, v, _units = cmems_latest_point(ds, variables, pos[1], pos[2])
    extra = {'sig_wave_height_m': fnum(v['VHM0'], 2), 'mean_wave_direction_from_deg': fnum(v['VMDR'], 0)}
    return [('waves', WAVES_COLUMNS, cmems_row(now, pos, valid, extra, f'Copernicus Marine {WAVES_DATASET} (model)'))]


CHL_CMEMS_DATASET = 'cmems_obs-oc_glo_bgc-plankton_nrt_l3-multi-4km_P1D'
CHL_CMEMS_COLUMNS = COMMON + ['product_valid_time_utc', 'product_age_days', 'chlor_a_mg_m3', 'source']


def fetch_chlorophyll_copernicus(now, pos, net, open_fn=None, as_of=False, valid_on_day=False, state=None, **_):
    open_fn = open_fn or cmems_open
    if valid_on_day:
        got = cmems_day(open_fn, CHL_CMEMS_DATASET, ['CHL'], pos, now, state, 'chlorophyll_copernicus',
                        f'Copernicus Marine {CHL_CMEMS_DATASET} (multi-sensor)', CHL_CMEMS_COLUMNS)
        if isinstance(got, list):
            return got
        valid, v, _units = got
    else:
        ds = open_fn(CHL_CMEMS_DATASET, ['CHL'], pos[1], pos[2], now - DAILY_LATENCY if as_of else now, days=10)
        valid, v, _units = cmems_latest_point(ds, ['CHL'], pos[1], pos[2])
    return [('chlorophyll_copernicus', CHL_CMEMS_COLUMNS,
             cmems_row(now, pos, valid, {'chlor_a_mg_m3': fnum(v['CHL'], 4)},
                       f'Copernicus Marine {CHL_CMEMS_DATASET} (multi-sensor)'))]


SST_OSTIA_DATASET = 'METOFFICE-GLO-SST-L4-NRT-OBS-SST-V2'
SST_OSTIA_COLUMNS = COMMON + ['product_valid_time_utc', 'product_age_days', 'sst_degC', 'sea_ice_fraction', 'source']


def fetch_sst_ostia(now, pos, net, open_fn=None, as_of=False, valid_on_day=False, state=None, **_):
    open_fn = open_fn or cmems_open
    variables = ['analysed_sst', 'sea_ice_fraction']
    if valid_on_day:
        got = cmems_day(open_fn, SST_OSTIA_DATASET, variables, pos, now, state, 'sst_ostia',
                        f'Copernicus Marine {SST_OSTIA_DATASET} (OSTIA)', SST_OSTIA_COLUMNS)
        if isinstance(got, list):
            return got
        valid, v, units = got
    else:
        ds = open_fn(SST_OSTIA_DATASET, variables, pos[1], pos[2], now - DAILY_LATENCY if as_of else now)
        valid, v, units = cmems_latest_point(ds, variables, pos[1], pos[2])
    sst = v['analysed_sst']
    if sst is not None:
        u = units.get('analysed_sst', '').lower()
        if u in ('kelvin', 'k'):
            sst -= 273.15
        elif u not in ('degree_c', 'degree_celsius', 'degrees_c', 'celsius'):
            raise ProductError(f'OSTIA analysed_sst units are {u!r}, expected kelvin or degree_C')
    return [('sst_ostia', SST_OSTIA_COLUMNS,
             cmems_row(now, pos, valid, {'sst_degC': fnum(sst, 3), 'sea_ice_fraction': fnum(v['sea_ice_fraction'], 2)},
                       f'Copernicus Marine {SST_OSTIA_DATASET} (OSTIA)'))]
