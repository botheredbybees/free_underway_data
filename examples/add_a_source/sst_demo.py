"""A fictional product, `sst_demo`, used to teach docs/sops/add-a-source.md.

It asks a made-up ERDDAP server (erddap.example.org does not exist) for the sea surface temperature in a small box around the
ship, the same way src/free_underway_data/sources/coastwatch.py does for the real MUR product.
"""
from free_underway_data.common import COMMON, common_fields
from free_underway_data.errors import ProductError
from free_underway_data.net import erddap_url, parse_erddap_csv
from free_underway_data.util import age_days, box_stats, fnum, parse_time

DEMO_SERVER = 'https://erddap.example.org/erddap'
DEMO_DATASET = 'demoSST'
BOX_DEG = 0.05
SST_DEMO_COLUMNS = COMMON + ['product_valid_time_utc', 'product_age_days', 'sst_demo_degC', 'box_cells', 'source']


def fetch_sst_demo(now, pos, net, state=None, options=None, **_):
    lat, lon = pos[1], pos[2]
    sel = f'[(last)][({lat - BOX_DEG:.3f}):({lat + BOX_DEG:.3f})][({lon - BOX_DEG:.3f}):({lon + BOX_DEG:.3f})]'
    url = erddap_url(DEMO_SERVER, DEMO_DATASET, 'griddap', f'sst{sel}')
    _, units, rows = parse_erddap_csv(net.get(url).text)
    if units.get('sst') != 'degree_C':
        raise ProductError(f"{DEMO_DATASET} sst units are {units.get('sst')!r}, expected degree_C")
    if not rows:
        raise ProductError(f'{DEMO_DATASET} returned no cells')
    valid = parse_time(rows[0]['time'])
    sst, _box_mean, _valid_fraction = box_stats(rows, 'sst', lat, lon)
    row = common_fields(now, pos)
    row.update({'product_valid_time_utc': rows[0]['time'], 'product_age_days': fnum(age_days(now, valid), 2),
                'sst_demo_degC': fnum(sst, 3), 'box_cells': str(len(rows)), 'source': f'Example ERDDAP {DEMO_DATASET}'})
    return [('sst_demo', SST_DEMO_COLUMNS, row)]
