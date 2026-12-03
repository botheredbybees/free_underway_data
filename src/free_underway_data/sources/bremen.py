# Sea ice from the University of Bremen AMSR2 daily GeoTIFFs (ASI algorithm, 3.125 km), Antarctic or Arctic grid.
#
# The Arctic grid constants were read from a real file, not assumed. File:
#   https://data.seaice.uni-bremen.de/amsr2/asi_daygrid_swath/n3125/2026/nov/Arctic3125/asi-AMSR2-n3125-20261125-v5.4.tif
# Printed by reading its TIFF tags with Pillow (the Antarctic file for the same day printed the same layout with
# shape (2656, 2528), tiepoint -3950000.0, 4350000.0, geokey 3976 and land count 1425720):
#
#   shape (3584, 2432)
#   scale (3125.0, 3125.0, 0.0) tiepoint (0.0, 0.0, 0.0, -3850000.0, 5850000.0, 0.0)
#   geokeys (1, 1, 0, 8, 1024, 0, 1, 32767, 1025, 0, 1, 1, 1026, 34737, 49, 0, 2049, 34737, 7, 49, 2054, 0, 1, 9102,
#            3072, 0, 1, 3413, 3073, 34737, 416, 56, 3076, 0, 1, 9001)
#   ascii WGS 84 / NSIDC Sea Ice Polar Stereographic North|WGS 84|ESRI PE String = PROJCS["WGS_1984_NSIDC_Sea_Ice_Polar_Stereographic_North",GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",SPHEROID["WGS_1984",6378137.0,298.257223563]],PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]],PROJECTION["Stereographic_North_Pole"],PARAMETER["False_Easting",0.0],PARAMETER["False_Northing",0.0],PARAMETER["Central_Meridian",-45.0],PARAMETER["Standard_Parallel_1",70.0],UNIT["Meter",1.0]]|
#   unique values (first 20): [ 0  1  2  3  4  5  6  7  8  9 10 11 12 13 14 15 16 17 18 19] land 120 count: 4538012
#   (all unique values: 0 to 100, and 120)
#
# What that says: geokey 3072 (ProjectedCSTypeGeoKey) is 3413, WGS 84, central meridian -45, true scale at 70 N:
# EPSG:3413, as expected. Cell 3125 m equals the scale tag. The tiepoint is the top-left corner, as in the Antarctic
# file, so x0 = -3850000, y0 = 5850000 and the grid spans x -3850000 .. 3750000, y -5350000 .. 5850000.
#
# Proof, with pyproj (always_xy) from EPSG:4326 to EPSG:3413 and the grid read the same way the code reads it:
#   - (lat 90, lon 0) -> x = 0.0, y = 0.0, inside the extent (row 1872, col 1232).
#   - Ten land points (Greenland summit 72.58 N 38.46 W, 72 N 40 W, Longyearbyen, Fairbanks, Alert, Novaya
#     Zemlya, Ellesmere, Taymyr, Iceland, Baffin Island) all fall on cells holding 120: 10 of 10.
#   - Ten ocean points (85 N 0 E gives 97, Fram Strait 99, Barents Sea 0, Hudson Bay 0, Baffin Bay 99, Norwegian
#     Sea 0, Bering Sea 0, Beaufort Sea 98, Laptev Sea 100, Kara Sea 0) all fall on 0 to 100 cells.
#   - EPSG:3995 (central meridian 0, true scale 71 N) gives only 4 of 10 land and 5 of 11 ocean points right.
#   - EPSG:3411 (the older Hughes ellipsoid) differs from EPSG:3413 by at most 70 m north of 60 N, under a fiftieth
#     of a cell, so the grid cannot tell them apart; the file itself declares 3413 and WGS 84.
#
# Land code: 120, as in the Antarctic file. In the Arctic file 120 also covers a pole hole: AMSR2 does not see the
# pole, and every cell within 95 km of it holds 120 (measured on the files of 26 to 28 November 2026; the block reaches 99 to 126 km at its far
# edge), so a ship there gets no concentration (the same as land) and a positive ice-edge distance (a known limitation).
# Concentration is 0 to 100 and a cell below SEA_ICE_EDGE_PCT counts as open water for the edge distance.
import datetime as dt
import fnmatch
import math
import os

import numpy as np

from ..common import COMMON, common_fields, empty_day_row
from ..config import DEFAULT_CACHE_DIR
from ..errors import NoDayField, ProductError
from ..util import age_days, fnum

CACHE_DIR = os.path.expanduser(DEFAULT_CACHE_DIR)

BREMEN = 'https://data.seaice.uni-bremen.de/amsr2'
SEA_ICE_DATASETS = {'antarctic': 'asi-AMSR2-s3125-v5.4', 'arctic': 'asi-AMSR2-n3125-v5.4'}      # the InfluxDB dataset tags too
HEMISPHERES = {
    'antarctic': {'url': BREMEN + '/asi_daygrid_swath/s3125/{y}/{mon}/Antarctic3125/'
                         'asi-AMSR2-s3125-{ymd}-v5.4.tif', 'crs': 'EPSG:3976', 'source': 'Bremen AMSR2 3.125 km v5.4'},
    'arctic': {'url': BREMEN + '/asi_daygrid_swath/n3125/{y}/{mon}/Arctic3125/'
                      'asi-AMSR2-n3125-{ymd}-v5.4.tif', 'crs': 'EPSG:3413',
               'source': 'Bremen AMSR2 3.125 km v5.4 (Arctic grid)'},
}
BREMEN_MAX_LAG_DAYS = 5
SEA_ICE_EDGE_PCT = 15
BREMEN_LAND = 120


SEA_ICE_COLUMNS = COMMON + ['product_valid_date', 'product_age_days', 'sea_ice_concentration_pct',
                            'sea_ice_concentration_3x3_mean_pct', 'ice_edge_distance_km', 'source']


# classic TIFF and BigTIFF, little and big endian: what a real map starts with, and a web page does not
TIFF_SIGNATURES = (b'II*\x00', b'MM\x00*', b'II+\x00', b'MM\x00+')


def _is_tiff(head):
    return head[:4] in TIFF_SIGNATURES


def find_bremen_file(now, net, cache_dir, hemisphere='antarctic', on_day=False):
    """Newest Bremen daily tif that exists (cached or downloadable): (path, valid date). Only a file that starts like a TIFF is
    kept: a proxy or captive portal answers 200 with a web page, and that must not be cached under the map's name.

    on_day (`history --valid-on-day`): only the map of the UTC day of `now`. Where the server says it has none (404) NoDayField is
    raised; any other failure, and a page that is no TIFF, is an ordinary error, so a dead server is not taken for a missing map."""
    os.makedirs(cache_dir, exist_ok=True)
    not_tiff = 0
    for back in ([0] if on_day else range(1, BREMEN_MAX_LAG_DAYS + 1)):
        day = (now - dt.timedelta(days=back)).date()
        url = HEMISPHERES[hemisphere]['url'].format(y=day.year, mon=day.strftime('%b').lower(), ymd=day.strftime('%Y%m%d'))
        path = os.path.join(cache_dir, os.path.basename(url))
        if os.path.exists(path):
            with open(path, 'rb') as f:
                if _is_tiff(f.read(4)):
                    return path, day
            os.remove(path)                    # a page cached by an earlier version: fetch it again
        try:
            r = net.get(url)
        except ProductError as e:
            if on_day:
                if str(e).startswith('HTTP 404'):
                    raise NoDayField(f'no Bremen AMSR2 file for {day}') from None
                raise
            continue
        if not _is_tiff(r.content):
            if on_day:
                raise ProductError(f'the answer for {day} is not a TIFF map: a proxy or login page?')
            not_tiff += 1
            continue
        tmp = path + '.part'
        with open(tmp, 'wb') as f:
            f.write(r.content)
        os.replace(tmp, path)
        return path, day
    extra = f' ({not_tiff} answer(s) were not a TIFF map: a proxy or login page?)' if not_tiff else ''
    raise ProductError(f'no Bremen AMSR2 file in the last {BREMEN_MAX_LAG_DAYS} days{extra}')


OWN_FILES = ('asi-AMSR2-*.tif', 'asi-AMSR2-*.tif.part')       # what find_bremen_file writes; nothing else in cache_dir is ours


def prune_cache(cache_dir, now, keep_days=7):
    """Delete the sea ice files this module downloaded more than keep_days ago. Other files in cache_dir are never touched."""
    try:
        names = os.listdir(cache_dir)
    except OSError:
        return
    for name in names:
        if not any(fnmatch.fnmatchcase(name, pattern) for pattern in OWN_FILES):
            continue
        p = os.path.join(cache_dir, name)
        try:
            if os.path.isfile(p) and now.timestamp() - os.path.getmtime(p) > keep_days * 86400:
                os.remove(p)
        except OSError:
            continue


def read_bremen_tif(path):
    from PIL import Image
    im = Image.open(path)
    tags = im.tag_v2
    try:
        scale = tags[33550]
        tie = tags[33922]
    except KeyError:
        raise ProductError(f'{path}: no GeoTIFF scale/tiepoint tags')
    grid = np.array(im)
    return grid, float(tie[3]), float(tie[4]), float(scale[0])


def sea_ice_from_grid(grid, x0, y0, cell, lat, lon, crs='EPSG:3976'):
    """(concentration at the ship cell, 3x3 mean, signed distance to the ice edge in km) from a Bremen grid."""
    from pyproj import Geod, Transformer
    to_xy = Transformer.from_crs('EPSG:4326', crs, always_xy=True)
    x, y = to_xy.transform(lon, lat)
    col = int(math.floor((x - x0) / cell))
    row = int(math.floor((y0 - y) / cell))
    nrow, ncol = grid.shape
    conc = mean3 = None
    inside = 0 <= row < nrow and 0 <= col < ncol
    if inside and grid[row, col] != BREMEN_LAND:
        conc = float(grid[row, col])
        r0, r1, c0, c1 = max(row - 1, 0), min(row + 2, nrow), max(col - 1, 0), min(col + 2, ncol)
        block = grid[r0:r1, c0:c1]
        block = block[block != BREMEN_LAND]
        mean3 = float(block.mean()) if block.size else None
    in_ice = conc is not None and conc >= SEA_ICE_EDGE_PCT
    ocean = grid != BREMEN_LAND
    target = ocean & (grid < SEA_ICE_EDGE_PCT) if in_ice else ocean & (grid >= SEA_ICE_EDGE_PCT)
    rr, cc = np.nonzero(target)
    distance = None
    if rr.size:
        px = x0 + (cc + 0.5) * cell
        py = y0 - (rr + 0.5) * cell
        d2 = (px - x) ** 2 + (py - y) ** 2
        n = min(50, d2.size)
        idx = np.argpartition(d2, n - 1)[:n]
        to_ll = Transformer.from_crs(crs, 'EPSG:4326', always_xy=True)
        lons, lats = to_ll.transform(px[idx], py[idx])
        geod = Geod(ellps='WGS84')
        _, _, dist_m = geod.inv(np.full(n, lon), np.full(n, lat), lons, lats)
        distance = float(np.min(dist_m)) / 1000.0
        if in_ice:
            distance = -distance
    return conc, mean3, distance


def fetch_sea_ice(now, pos, net, cache_dir=CACHE_DIR, options=None, valid_on_day=False, state=None, **_):
    hemisphere = (options or {}).get('hemisphere', 'antarctic')
    if hemisphere == 'both':
        hemisphere = 'antarctic' if pos[1] < 0 else 'arctic'
    spec = HEMISPHERES[hemisphere]
    if valid_on_day:
        try:
            path, day = find_bremen_file(now, net, cache_dir, hemisphere, on_day=True)
        except NoDayField:
            return [('sea_ice', SEA_ICE_COLUMNS, empty_day_row('sea_ice', now, pos, spec['source'], state, SEA_ICE_COLUMNS))]
    else:
        path, day = find_bremen_file(now, net, cache_dir, hemisphere)
    prune_cache(cache_dir, now)
    grid, x0, y0, cell = read_bremen_tif(path)
    conc, mean3, dist = sea_ice_from_grid(grid, x0, y0, cell, pos[1], pos[2], crs=spec['crs'])
    valid = dt.datetime(day.year, day.month, day.day, tzinfo=dt.timezone.utc)
    row = common_fields(now, pos)
    row.update({'product_valid_date': day.isoformat(), 'product_age_days': fnum(age_days(now, valid), 2),
                'sea_ice_concentration_pct': fnum(conc, 1), 'sea_ice_concentration_3x3_mean_pct': fnum(mean3, 1),
                'ice_edge_distance_km': fnum(dist, 1), 'source': spec['source']})
    return [('sea_ice', SEA_ICE_COLUMNS, row)]
