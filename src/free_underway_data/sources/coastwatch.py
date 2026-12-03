from ..common import COMMON, common_fields, day_bounds, empty_day_row
from ..errors import ProductError
from ..net import erddap_url, parse_erddap_csv
import datetime as dt

from ..util import age_days, box_stats, fnum, parse_time


COASTWATCH = 'https://coastwatch.pfeg.noaa.gov/erddap'
SST_DATASET = 'jplMURSST41'
# The VIIRS dataset moved on the server: nesdisVHNnoaa20chlaDaily on coastwatch.pfeg.noaa.gov now answers 302 to this one.
CHL_SERVER = 'https://coastwatch.noaa.gov/erddap'
CHL_DATASET = 'noaacwN20VIIRSchlaDaily'
CHL_UNITS = ('mgm^-3', 'mgm-3', 'mg/m3', 'mg/m^3')     # milligram per cubic metre, as the server writes it and as people respell it


def _unit_key(text):
    """A unit text in lower case without spaces, dots and stars, so that `mg m^-3`, `mg  m-3` and `mg.m-3` compare equal.

    The `^` is kept on purpose: `mg m^3` (a positive exponent) is a different unit and must not pass for `mg m^-3`."""
    return ''.join(c for c in str(text).lower() if c not in ' .*')
DAILY_LATENCY = dt.timedelta(days=1)    # sampling the past: a daily product is used only once it is a day old, as on the ship
SST_HISTORY_DAYS = 5          # asking for the past: the newest product in this many days up to the sample time
CHL_HISTORY_DAYS = 10         # ocean colour has more gaps


def _time_selector(now, as_of, days, on_day=False):
    """`(last)` for a live run. For a run that samples the past (as_of): the days up to the sample time, of which the newest
    product is kept (see _newest_time). With on_day (`history --valid-on-day`): the sample's own UTC day."""
    stamp = lambda t: t.strftime('%Y-%m-%dT%H:%M:%SZ')
    if on_day:
        first, last = day_bounds(now)
        return f'({stamp(first)}):({stamp(last)})'
    if not as_of:
        return '(last)'
    end = now - DAILY_LATENCY
    return f'({stamp(end - dt.timedelta(days=days))}):({stamp(end)})'


def _rows_of_day(rows, now):
    """The rows stamped on the UTC day of `now` (ERDDAP answers a range with no time in it with the nearest time it has, which can be
    another day: that is no field for this day)."""
    day = now.strftime('%Y-%m-%d')
    return [r for r in rows if r['time'][:10] == day]


def _get_day(net, url, now):
    """(units, rows) of the sample day. ERDDAP answers 404 for a query with no matching rows: that is a day with no field, an empty list.
    Any other failure is an error, so that a server that is down is not taken for a day without data."""
    try:
        _, units, rows = parse_erddap_csv(net.get(url).text)
    except ProductError as e:
        if str(e).startswith('HTTP 404'):
            return {}, []
        raise
    return units, _rows_of_day(rows, now)


def _newest_time(rows, now, as_of):
    """The rows of the newest time that is at least a day before `now`, when several days were asked for. ERDDAP moves the end of
    a time range to the nearest time it has, which can be a day AFTER the end asked for where the data has gaps: such rows are
    dropped here. A day of delay is kept because a daily product stamped for noon is made from passes up to the end of that day."""
    if not as_of or not rows:
        return rows
    limit = (now - DAILY_LATENCY).strftime('%Y-%m-%dT%H:%M:%SZ')
    rows = [r for r in rows if r['time'] <= limit]          # ISO times of one format sort as text
    if not rows:
        return rows
    newest = max(r['time'] for r in rows)
    return [r for r in rows if r['time'] == newest]


SST_BOX_DEG = 0.05
CHL_BOX_DEG = 0.1
SST_COLUMNS = COMMON + ['product_valid_time_utc', 'product_age_days', 'sst_degC', 'sst_box_mean_degC',
                        'sea_ice_fraction', 'box_cells', 'source']


def fetch_sst(now, pos, net, as_of=False, valid_on_day=False, state=None, **_):
    lat, lon = pos[1], pos[2]
    sel = f'[{_time_selector(now, as_of, SST_HISTORY_DAYS, valid_on_day)}][({lat - SST_BOX_DEG:.3f}):({lat + SST_BOX_DEG:.3f})][({lon - SST_BOX_DEG:.3f}):({lon + SST_BOX_DEG:.3f})]'
    url = erddap_url(COASTWATCH, SST_DATASET, 'griddap', f'analysed_sst{sel},sea_ice_fraction{sel}')
    source = f'NOAA CoastWatch ERDDAP {SST_DATASET} (MUR v4.1)'
    if valid_on_day:
        units, rows = _get_day(net, url, now)
        if not rows:
            return [('sst_mur', SST_COLUMNS, empty_day_row('sst_mur', now, pos, source, state, SST_COLUMNS))]
    else:
        _, units, rows = parse_erddap_csv(net.get(url).text)
        rows = _newest_time(rows, now, as_of)
    if units.get('analysed_sst') not in ('degree_C', 'degree_Celsius', 'degrees_C'):
        raise ProductError(f"MUR analysed_sst units are {units.get('analysed_sst')!r}, expected degree_C")
    if not rows:
        raise ProductError('MUR returned no cells')
    valid = parse_time(rows[0]['time'])
    sst, sst_mean, _frac = box_stats(rows, 'analysed_sst', lat, lon)
    ice, _, _ = box_stats(rows, 'sea_ice_fraction', lat, lon)
    row = common_fields(now, pos)
    row.update({'product_valid_time_utc': rows[0]['time'], 'product_age_days': fnum(age_days(now, valid), 2),
                'sst_degC': fnum(sst, 3), 'sst_box_mean_degC': fnum(sst_mean, 3), 'sea_ice_fraction': fnum(ice, 2),
                'box_cells': str(len(rows)), 'source': source})
    return [('sst_mur', SST_COLUMNS, row)]


CHL_COLUMNS = COMMON + ['product_valid_time_utc', 'product_age_days', 'chlor_a_mg_m3', 'chlor_a_box_mean_mg_m3',
                        'chlor_a_box_valid_fraction', 'box_cells', 'source']


def fetch_ocean_colour(now, pos, net, as_of=False, valid_on_day=False, state=None, **_):
    lat, lon = pos[1], pos[2]
    sel = (f'[{_time_selector(now, as_of, CHL_HISTORY_DAYS, valid_on_day)}][(0.0)][({lat - CHL_BOX_DEG:.3f}):({lat + CHL_BOX_DEG:.3f})]'
           f'[({lon - CHL_BOX_DEG:.3f}):({lon + CHL_BOX_DEG:.3f})]')
    url = erddap_url(CHL_SERVER, CHL_DATASET, 'griddap', f'chlor_a{sel}')
    source = f'NOAA CoastWatch ERDDAP {CHL_DATASET} (VIIRS NOAA-20 NRT)'
    if valid_on_day:
        units, rows = _get_day(net, url, now)
        if not rows:
            return [('chlorophyll_noaa20', CHL_COLUMNS, empty_day_row('chlorophyll_noaa20', now, pos, source, state, CHL_COLUMNS))]
    else:
        _, units, rows = parse_erddap_csv(net.get(url).text)
        rows = _newest_time(rows, now, as_of)
    if _unit_key(units.get('chlor_a')) not in CHL_UNITS:
        raise ProductError(f"VIIRS chlor_a units are {units.get('chlor_a')!r}, expected mg m^-3")
    if not rows:
        raise ProductError('NOAA-20 chlorophyll returned no cells')
    valid = parse_time(rows[0]['time'])
    chl, chl_mean, frac = box_stats(rows, 'chlor_a', lat, lon)
    row = common_fields(now, pos)
    row.update({'product_valid_time_utc': rows[0]['time'], 'product_age_days': fnum(age_days(now, valid), 2),
                'chlor_a_mg_m3': fnum(chl, 4), 'chlor_a_box_mean_mg_m3': fnum(chl_mean, 4),
                'chlor_a_box_valid_fraction': fnum(frac, 2), 'box_cells': str(len(rows)),
                'source': source})
    return [('chlorophyll_noaa20', CHL_COLUMNS, row)]
