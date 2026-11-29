from ..common import COMMON, common_fields
from ..errors import ProductError
from ..net import erddap_url, parse_erddap_csv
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
SST_BOX_DEG = 0.05
CHL_BOX_DEG = 0.1
SST_COLUMNS = COMMON + ['product_valid_time_utc', 'product_age_days', 'sst_degC', 'sst_box_mean_degC',
                        'sea_ice_fraction', 'box_cells', 'source']


def fetch_sst(now, pos, net, **_):
    lat, lon = pos[1], pos[2]
    sel = f'[(last)][({lat - SST_BOX_DEG:.3f}):({lat + SST_BOX_DEG:.3f})][({lon - SST_BOX_DEG:.3f}):({lon + SST_BOX_DEG:.3f})]'
    url = erddap_url(COASTWATCH, SST_DATASET, 'griddap', f'analysed_sst{sel},sea_ice_fraction{sel}')
    _, units, rows = parse_erddap_csv(net.get(url).text)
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
                'box_cells': str(len(rows)), 'source': f'NOAA CoastWatch ERDDAP {SST_DATASET} (MUR v4.1)'})
    return [('sst_mur', SST_COLUMNS, row)]


CHL_COLUMNS = COMMON + ['product_valid_time_utc', 'product_age_days', 'chlor_a_mg_m3', 'chlor_a_box_mean_mg_m3',
                        'chlor_a_box_valid_fraction', 'box_cells', 'source']


def fetch_ocean_colour(now, pos, net, **_):
    lat, lon = pos[1], pos[2]
    sel = (f'[(last)][(0.0)][({lat - CHL_BOX_DEG:.3f}):({lat + CHL_BOX_DEG:.3f})]'
           f'[({lon - CHL_BOX_DEG:.3f}):({lon + CHL_BOX_DEG:.3f})]')
    url = erddap_url(CHL_SERVER, CHL_DATASET, 'griddap', f'chlor_a{sel}')
    _, units, rows = parse_erddap_csv(net.get(url).text)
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
                'source': f'NOAA CoastWatch ERDDAP {CHL_DATASET} (VIIRS NOAA-20 NRT)'})
    return [('chlorophyll_noaa20', CHL_COLUMNS, row)]
