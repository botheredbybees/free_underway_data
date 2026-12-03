#!/usr/bin/env python3
# FROZEN REFERENCE, NOT PART OF THE PACKAGE. The script this tool grew out of, kept so that tests/golden can prove the package writes
# the same files. Only ticket references, internal names and internal addresses were removed (tests/test_scrub.py); no behaviour
# was changed. Do not edit it to follow the package: a difference the golden tests find is the thing they exist to show.
"""Satellite, model and Argo context at the ship's position, as CSV sidecars.

Reads the ship position from the hourly underway merger CSV, asks each source for a small subset around it, and appends
one row per product per run to

    <VoyageData>/<voyage>/satellite_and_argo_data/<source>/<product>/<product>_YYYY-MM-DD.csv
    (the Argo files sit directly in argo/ : see FILES)

The folder is picked up by Marshall's regular voyage copy to the NAS and read by ERDDAP. Nothing here
touches the merged NetCDF/CSV product.

Rules the files follow:
  * A satellite value is not a ship measurement: every row carries the product's valid time, its age in days, and its
    source, so a reader can tell how old the value is and where it came from.
  * A missing value (cloud, ice, no pass, product not yet published) is an empty field, never filled or held forward.
  * The job never creates the voyage folder itself (OpenVDM does); if it is missing, nothing is written.

Products: sea_ice (Bremen AMSR2 3.125 km: concentration and distance to the ice edge), sst_mur and chlorophyll_noaa20 (NOAA
CoastWatch ERDDAP), argo and argo_bgc (profiles in range, Ifremer ERDDAP) need no account. sst_ostia, chlorophyll_copernicus,
currents_sea_level and waves use the Copernicus Marine account in .env (COPERNICUSMARINE_SERVICE_USERNAME/PASSWORD), which
needs the copernicusmarine package and so Python 3.10 or newer. A product that cannot be fetched is reported and skipped.

Every row is also sent to InfluxDB (satellite_and_argo_influx.py; bucket satellite_context) when INFLUX_TOKEN is set; a failure
there is reported and does not fail the job, and `--influx-backfill` resends the CSVs already written.

Exit code: 0 if the ship position was read and at least one product worked, or when there is nothing to do yet (the
voyage folder or its position file does not exist) or the voyage is in --skip-voyages; 1 otherwise.
"""
import argparse
import csv
import datetime as dt
import io
import json
import math
import os
import re
import sys
import time
import urllib.parse

import numpy as np
import requests

import satellite_and_argo_influx as sinflux

VOYAGE_ROOT = '/mnt/data/VoyageData'
OUT_DIRNAME = 'satellite_and_argo_data'
POSITION_CSV = 'underwaymerger/uwy_data_1min_resolution.csv'
POSITION_COLUMNS = ('_time', 'latitude-[deg]', 'longitude-[deg]')
MAX_POSITION_AGE_HOURS = 3.0
CRUISE_ID_URL = 'http://openvdm.example/api/warehouse/getCruiseID'
STATE_FILE = os.path.expanduser('~/logs/satellite_and_argo_state.json')
CACHE_DIR = os.path.expanduser('~/satellite_cache')
ENV_FILE = os.path.expanduser('~/cron-jobs/.env')

COASTWATCH = 'https://coastwatch.pfeg.noaa.gov/erddap'
IFREMER = 'https://erddap.ifremer.fr/erddap'
BREMEN_URL = ('https://data.seaice.uni-bremen.de/amsr2/asi_daygrid_swath/s3125/'
              '{y}/{mon}/Antarctic3125/asi-AMSR2-s3125-{ymd}-v5.4.tif')
BREMEN_MAX_LAG_DAYS = 5
SEA_ICE_EDGE_PCT = 15
BREMEN_LAND = 120
SST_DATASET = 'jplMURSST41'
CHL_DATASET = 'nesdisVHNnoaa20chlaDaily'
SST_BOX_DEG = 0.05
CHL_BOX_DEG = 0.1
ARGO_RADIUS_KM = 300.0
ARGO_DAYS = 10
ARGO_MAX_NEW_PER_RUN = 40
ARGO_SEEN_KEEP = 5000
NEAR_SURFACE_DBAR = 15
HTTP_TIMEOUT = (10, 60)        # connect, read: a dead server must not hold the run for minutes
EARTH_RADIUS_KM = 6371.0088

README = """Satellite, model and Argo context at the ship's position

Written by a job (satellite_and_argo_sidecars.py). One folder per data source, a folder per product
inside it, one CSV per UTC day. These are NOT ship measurements: each row is a satellite, model or Argo value sampled at the
ship's position when the job ran. Every row gives the product's valid time and its age in days, and the source.

Empty field = no value (cloud, ice, no pass, product not yet published). Nothing is interpolated or held forward.
Times are UTC. Positions are decimal degrees (WGS84), east and north positive.

  bremen_amsr2/sea_ice/                        Bremen AMSR2 sea ice concentration (3.125 km, daily), at the ship cell
                           and a 3x3 cell mean, and the distance to the ice edge (nearest cell of at least 15 %
                           concentration; negative inside the ice, where it is the distance to the nearest open-water
                           cell). The grid is square, so it reaches only to about 55 S at the middle of its edges (further
                           north toward its corners): where the ship is outside the grid the concentration is empty and
                           the distance is still given. Source: University of Bremen (Spreen et al.), asi-AMSR2 v5.4.
  noaa_coastwatch/sst_mur/                     MUR L4 SST (0.01 degree, daily) from NOAA CoastWatch ERDDAP (jplMURSST41),
                           nearest cell and a 0.1 degree box mean, with the product's sea ice fraction. The copy can lag
                           by a few days.
  noaa_coastwatch/chlorophyll_noaa20/          VIIRS NOAA-20 chlorophyll-a, near real time, daily, 4 km
                           (nesdisVHNnoaa20chlaDaily) from NOAA CoastWatch ERDDAP. Mostly empty in cloud and low sun; the
                           copy can lag by days to weeks.
  copernicus_marine/sst_ostia/                 OSTIA L4 SST and sea ice fraction (daily), nearest cell.
  copernicus_marine/chlorophyll_copernicus/    Multi-sensor chlorophyll-a, near real time, daily, 4 km, nearest cell.
  copernicus_marine/currents_sea_level/        Absolute dynamic topography, sea level anomaly and geostrophic currents
                           (0.125 degree, daily, altimetry, near real time). The direction is the one the water flows TOWARD.
  copernicus_marine/waves/                     Significant wave height and mean wave direction (the direction the waves
                           come FROM) from the global wave model (0.083 degree, 3-hourly). A model, not an observation.
  argo/argo_profiles_nearby_<date>.csv         Argo profiles within the search radius in the last days, one row per
                           profile, listed once when first seen, with the float model (platform_type, wmo_inst_type) and the
                           shallowest temperature and salinity in the top 15 dbar with their quality flags. Source: Argo GDAC
                           via the Ifremer ERDDAP. data_mode: R real time, A adjusted, D delayed. The adjusted values at that
                           same level are in the levels file below, and in the InfluxDB point, not in this file.
  argo/argo_bgc_profiles_nearby_<date>.csv     The same for floats with biogeochemical sensors (oxygen, nitrate, pH,
                           chlorophyll, backscatter, PAR). Each sensor gives its shallowest valid value in the top 15 dbar,
                           which can be at a different depth for each sensor (the depth of temperature is pres_dbar), and its
                           own quality flag. This dataset has no data_mode. Near-surface sensor values are often flagged
                           probably bad (3) or bad (4): use the flags. The adjusted values of each sensor (and of temperature
                           and salinity), from the same level as the raw value, are in the InfluxDB point only, not in this
                           file or the levels file.
  argo/argo_profile_levels_nearby_<date>.csv  Every level of each core profile listed in the file above (one row per
                           level, shallowest first): pressure, temperature and salinity as reported and the adjusted values,
                           each with its quality flag. Join to the profile file on platform_number and cycle_number.
  argo/argo_bgc_profile_levels_nearby_<date>.csv  Every level of each BGC profile: pressure, temperature, salinity and
                           the biogeochemical sensors, each with its quality flag, as delivered in the Argo synthetic profile.
  noaa_osmc/drifters/drifters_nearby_<date>.csv Surface drifting buoys (GTS data from NOAA OSMC) within 500 km of the ship: one
                           row per observation, listed once when first seen, with the buoy's WMO number (platform_code), the
                           observation time and age, its position and distance from the ship, the sea surface temperature
                           (sst_degC) and, on buoys with a barometer, the sea level pressure (slp_hPa). Often no drifter is in
                           range and nothing is written. There are no quality flags: a position that jumps away from the
                           buoy's own track is dropped and an impossible value is left empty. Our own drifters cannot be told
                           apart from the others in this feed.
  Argo quality flags: 0 not checked, 1 good, 2 probably good, 3 probably bad, 4 bad, 5 changed, 8 estimated or
  interpolated, 9 missing; blank = no value.

The same values are also in InfluxDB (bucket satellite_context) for Grafana: the position-sampled products stamped with the
time of the ship position, Argo stamped with the profile time. These CSV files are the record.

Attribution: Generated using E.U. Copernicus Marine Service Information. Sea ice: University of Bremen. SST and chlorophyll
from NOAA CoastWatch and NASA/NOAA VIIRS. Argo data were collected and made freely available by the International Argo
Program and the national programs that contribute to it. Check each source's terms of use before publishing these data
further.
"""


class ProductError(Exception):
    """A product could not be fetched or read: reported, and the other products still run."""


class NoPosition(Exception):
    """No usable, recent ship position: nothing is written."""


class NothingToDo(NoPosition):
    """The voyage folder or its position file does not exist yet (a new voyage): not a failure, nothing is written."""


# ---------------------------------------------------------------------------------------------------------------------
# Ship position and voyage

def read_position(path, now, max_age_hours=MAX_POSITION_AGE_HOURS):
    """Last valid (time, lat, lon) in the underway merger 1-minute CSV, or raise NoPosition.

    Only the tail of the file is read. The file is rebuilt in place every hour, so its last line may be cut off in the middle of
    a number (140.12345 cut after "14" is still a valid longitude): a line is used only if the file ends with a newline after
    it and it has as many cells as the header."""
    try:
        with open(path, 'rb') as f:
            header = f.readline().decode('utf-8', 'replace').strip().split(',')
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(size - 65536, 0))
            text = f.read().decode('utf-8', 'replace')
    except FileNotFoundError:
        raise NothingToDo(f'cannot read {path}: it does not exist yet')
    except OSError as e:
        raise NoPosition(f'cannot read {path}: {e}')
    try:
        i_t, i_lat, i_lon = (header.index(c) for c in POSITION_COLUMNS)
    except ValueError:
        raise NoPosition(f'{path}: columns {POSITION_COLUMNS} not all in the header')
    tail = text.splitlines()
    if tail and not text.endswith(('\n', '\r')):
        tail.pop()                      # the file does not end with a newline: the last line may be cut off
    for line in reversed(tail):
        cells = line.split(',')
        if len(cells) != len(header):
            continue
        try:
            t = dt.datetime.strptime(cells[i_t], '%Y-%m-%d %H:%M').replace(tzinfo=dt.timezone.utc)
            lat, lon = float(cells[i_lat]), float(cells[i_lon])
        except ValueError:
            continue
        if not (math.isfinite(lat) and math.isfinite(lon)) or abs(lat) > 90 or abs(lon) > 360:
            continue
        age = (now - t).total_seconds() / 3600.0
        if age > max_age_hours:
            raise NoPosition(f'newest position in {path} is {age:.1f} h old (limit {max_age_hours} h)')
        if lon > 180.0 or lon < -180.0:
            lon = ((lon + 180.0) % 360.0) - 180.0
        return t, lat, lon
    raise NoPosition(f'no valid position in the tail of {path}')


def current_voyage():
    """The voyage OpenVDM is on. getCruiseID answers {"cruiseID": "202600001"}; anything else is an error, not a voyage."""
    r = requests.get(CRUISE_ID_URL, timeout=30)
    r.raise_for_status()
    try:
        voyage = r.json()['cruiseID']
    except (ValueError, KeyError, TypeError):
        raise RuntimeError(f'OpenVDM getCruiseID answered without a cruiseID: {r.text[:80]!r}')
    if not isinstance(voyage, str) or not re.fullmatch(r'[A-Za-z0-9_]+', voyage):
        raise RuntimeError(f'OpenVDM getCruiseID gave {voyage!r}, which is not a voyage ID')
    return voyage


# ---------------------------------------------------------------------------------------------------------------------
# HTTP and ERDDAP helpers

class Net:
    """Counts downloaded bytes, retries 5xx and timeouts, treats 404 as 'no data'.

    A host that could not be reached at all is not tried again in the same run (the run is not held up by a dead server)."""

    def __init__(self, sleep=time.sleep, retries=3):
        self.bytes = 0
        self.sleep = sleep
        self.retries = retries
        self.dead_hosts = set()

    def get(self, url):
        host = urllib.parse.urlparse(url).netloc
        if host in self.dead_hosts:
            raise ProductError(f'{host} did not answer earlier in this run')
        last = None
        for attempt in range(self.retries):
            try:
                r = requests.get(url, timeout=HTTP_TIMEOUT)
            except requests.RequestException as e:
                last = f'{type(e).__name__}: {str(e)[:120]}'
                if isinstance(e, (requests.ConnectionError, requests.Timeout)) and attempt >= 1:
                    self.dead_hosts.add(host)
                    break
            else:
                if r.status_code == 200:
                    self.bytes += len(r.content)
                    return r
                if r.status_code in (400, 404):
                    # ERDDAP answers 404 for a query with no matching rows; 400 for a bad query.
                    raise ProductError(f'HTTP {r.status_code} from {url[:120]}: {r.text.strip()[:200]}')
                last = f'HTTP {r.status_code}'
            if attempt + 1 < self.retries:
                self.sleep(2 * (2 ** attempt))
        raise ProductError(f'{host}: {last}')


def erddap_url(base, dataset, kind, query):
    # Tomcat rejects raw [ ] < > and quotes in the query, so they are percent-encoded; commas and parentheses stay.
    return f'{base}/{kind}/{dataset}.csv?' + urllib.parse.quote(query, safe='=&,:()-._')


def parse_erddap_csv(text):
    """(columns, units, rows) from an ERDDAP .csv answer: two header lines (names, units), NaN/empty as None."""
    reader = csv.reader(io.StringIO(text))
    try:
        columns = next(reader)
        units = next(reader)
    except StopIteration:
        raise ProductError('ERDDAP answer has no header')
    rows = []
    for cells in reader:
        if len(cells) != len(columns):
            continue
        rows.append({c: (None if v in ('', 'NaN') else v) for c, v in zip(columns, cells)})
    return columns, dict(zip(columns, units)), rows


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


# ---------------------------------------------------------------------------------------------------------------------
# Products. Each returns a list of (subfolder, columns, row dict) so that Argo can write one row per profile.

COMMON = ['run_time_utc', 'ship_time_utc', 'ship_latitude', 'ship_longitude']


def common_fields(now, pos):
    t, lat, lon = pos
    return {'run_time_utc': now.strftime('%Y-%m-%dT%H:%M:%SZ'), 'ship_time_utc': t.strftime('%Y-%m-%dT%H:%M:%SZ'),
            'ship_latitude': fnum(lat, 5), 'ship_longitude': fnum(lon, 5)}


SEA_ICE_COLUMNS = COMMON + ['product_valid_date', 'product_age_days', 'sea_ice_concentration_pct',
                            'sea_ice_concentration_3x3_mean_pct', 'ice_edge_distance_km', 'source']


def find_bremen_file(now, net, cache_dir):
    """Newest Bremen daily tif that exists (cached or downloadable): (path, valid date)."""
    os.makedirs(cache_dir, exist_ok=True)
    for back in range(1, BREMEN_MAX_LAG_DAYS + 1):
        day = (now - dt.timedelta(days=back)).date()
        url = BREMEN_URL.format(y=day.year, mon=day.strftime('%b').lower(), ymd=day.strftime('%Y%m%d'))
        path = os.path.join(cache_dir, os.path.basename(url))
        if os.path.exists(path):
            return path, day
        try:
            r = net.get(url)
        except ProductError:
            continue
        tmp = path + '.part'
        with open(tmp, 'wb') as f:
            f.write(r.content)
        os.replace(tmp, path)
        return path, day
    raise ProductError(f'no Bremen AMSR2 file in the last {BREMEN_MAX_LAG_DAYS} days')


def prune_cache(cache_dir, now, keep_days=7):
    try:
        for name in os.listdir(cache_dir):
            p = os.path.join(cache_dir, name)
            if now.timestamp() - os.path.getmtime(p) > keep_days * 86400:
                os.remove(p)
    except OSError:
        pass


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


def sea_ice_from_grid(grid, x0, y0, cell, lat, lon):
    """(concentration at the ship cell, 3x3 mean, signed distance to the ice edge in km) from a Bremen grid."""
    from pyproj import Geod, Transformer
    to_xy = Transformer.from_crs('EPSG:4326', 'EPSG:3976', always_xy=True)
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
        to_ll = Transformer.from_crs('EPSG:3976', 'EPSG:4326', always_xy=True)
        lons, lats = to_ll.transform(px[idx], py[idx])
        geod = Geod(ellps='WGS84')
        _, _, dist_m = geod.inv(np.full(n, lon), np.full(n, lat), lons, lats)
        distance = float(np.min(dist_m)) / 1000.0
        if in_ice:
            distance = -distance
    return conc, mean3, distance


def fetch_sea_ice(now, pos, net, cache_dir=CACHE_DIR, **_):
    path, day = find_bremen_file(now, net, cache_dir)
    prune_cache(cache_dir, now)
    grid, x0, y0, cell = read_bremen_tif(path)
    conc, mean3, dist = sea_ice_from_grid(grid, x0, y0, cell, pos[1], pos[2])
    valid = dt.datetime(day.year, day.month, day.day, tzinfo=dt.timezone.utc)
    row = common_fields(now, pos)
    row.update({'product_valid_date': day.isoformat(), 'product_age_days': fnum(age_days(now, valid), 2),
                'sea_ice_concentration_pct': fnum(conc, 1), 'sea_ice_concentration_3x3_mean_pct': fnum(mean3, 1),
                'ice_edge_distance_km': fnum(dist, 1), 'source': 'Bremen AMSR2 3.125 km v5.4'})
    return [('sea_ice', SEA_ICE_COLUMNS, row)]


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
    url = erddap_url(COASTWATCH, CHL_DATASET, 'griddap', f'chlor_a{sel}')
    _, units, rows = parse_erddap_csv(net.get(url).text)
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


ARGO_CORE_DATASET = 'ArgoFloats'
ARGO_BGC_DATASET = 'ArgoFloats-synthetic-BGC'
# Platform types that reported profiles to the Argo GDAC in the 12 months to Nov 2026 (the suite of float models in the
# ship's catalogue). A type outside this list is noted in the job's status so the catalogue can be extended.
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
# The adjusted value and QC of each sensor (ERDDAP variable <name>_adjusted, <name>_adjusted_qc): (ERDDAP variable, value column,
# QC column, digits). InfluxDB only: not in ARGO_BGC_COLUMNS or ARGO_BGC_LEVEL_COLUMNS, so the CSVs do not change.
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


def argo_profiles_in_range(now, lat, lon, net, radius_km=ARGO_RADIUS_KM, days=ARGO_DAYS, dataset=ARGO_CORE_DATASET):
    """Profiles within radius_km of the position in the last days: [{platform_number, cycle_number, time, ..., distance_km}]."""
    dlat = radius_km / 111.2
    dlon = min(180.0, radius_km / (111.2 * max(math.cos(math.radians(lat)), 0.05)))
    since = (now - dt.timedelta(days=days)).strftime('%Y-%m-%dT%H:%M:%SZ')
    fields = 'platform_number,cycle_number,time,latitude,longitude,platform_type,wmo_inst_type'
    if dataset == ARGO_CORE_DATASET:
        fields += ',data_mode'                      # the synthetic BGC dataset has no data_mode
    found = {}
    for lo, hi in longitude_ranges(lon, dlon):
        q = (f'{fields}&time>={since}'
             f'&latitude>={lat - dlat:.3f}&latitude<={lat + dlat:.3f}&longitude>={lo:.3f}&longitude<={hi:.3f}&distinct()')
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
                         # asked for the InfluxDB point only; not written to the levels CSV
                         + ['temp_adjusted', 'temp_adjusted_qc', 'psal_adjusted', 'psal_adjusted_qc']
                         + [x for v in ARGO_BGC_VARS for x in (v[0] + '_adjusted', v[0] + '_adjusted_qc')])
ARGO_BGC_LEVEL_COLUMNS = (['platform_number', 'cycle_number', 'profile_time_utc', 'pres_dbar', 'pres_qc', 'temp_degC',
                           'temp_qc', 'psal_psu', 'psal_qc'] + [c for v in ARGO_BGC_VARS for c in (v[1], v[2])])
ARGO_BGC_MAX_NEW_PER_RUN = 15          # BGC profiles have many more levels and variables


def argo_levels(platform, cycle, net, dataset=ARGO_CORE_DATASET, fields=None, max_pres=None):
    """One profile's levels, shallowest first, as ERDDAP rows (all levels unless max_pres is given) and the units."""
    fields = fields or ['pres', 'temp', 'temp_qc', 'psal', 'psal_qc']
    q = f'{",".join(fields)}&platform_number="{platform}"&cycle_number={cycle}'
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
    """The float's adjusted temperature and salinity (and their QC flags) at the summary row's level, for the InfluxDB point.
    Empty for a real-time-mode float. Kept out of ARGO_COLUMNS on purpose: the CSV record and the ERDDAP dataset do not change."""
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


def fetch_argo(now, pos, net, state=None, **_):
    """Core Argo profiles in range: a summary row per profile (shallowest temperature and salinity) and every level."""
    state = state if state is not None else {}
    seen = state.get('argo_seen', [])
    seen_set = set(seen)
    profiles = argo_profiles_in_range(now, pos[1], pos[2], net)
    new = [p for p in profiles if f"{p['platform_number']}:{p['cycle_number']}" not in seen_set]
    out, newly_seen = [], []           # the state changes only after every profile worked: a failed run loses nothing
    for p in new[:ARGO_MAX_NEW_PER_RUN]:
        rows, _units = argo_levels(p['platform_number'], p['cycle_number'], net, ARGO_CORE_DATASET, ARGO_CORE_LEVEL_FIELDS)
        level = shallowest_with(rows, 'temp') or {}
        row = argo_row_common(now, pos, p)
        row.update({'data_mode': p.get('data_mode') or '', 'pres_dbar': fnum(level.get('pres'), 1),
                    'temp_degC': fnum(level.get('temp'), 3), 'temp_qc': (level.get('temp_qc') or '').strip(),
                    'psal_psu': fnum(level.get('psal'), 3), 'psal_qc': (level.get('psal_qc') or '').strip(),
                    'source': f'Argo GDAC via Ifremer ERDDAP {ARGO_CORE_DATASET}'})
        row.update(argo_adjusted_fields(level))        # InfluxDB only: not in ARGO_COLUMNS, so the CSV is unchanged
        out.append(('argo', ARGO_COLUMNS, row))
        out.extend(('argo_levels', ARGO_LEVEL_COLUMNS, lr) for lr in argo_level_rows(p, rows, ARGO_LEVEL_COLUMNS, ARGO_CORE_LEVEL_MAP))
        newly_seen.append(f"{p['platform_number']}:{p['cycle_number']}")
    note_platform_types(state, 'argo', profiles)
    seen.extend(newly_seen)
    del seen[:-ARGO_SEEN_KEEP]
    state['argo_seen'] = seen
    state['argo_last_in_range'] = len(profiles)
    state['argo_last_new'] = len(new[:ARGO_MAX_NEW_PER_RUN])
    return out


def fetch_argo_bgc(now, pos, net, state=None, **_):
    """Biogeochemical floats: a summary row per profile (each sensor's shallowest valid value in the top NEAR_SURFACE_DBAR,
    with its QC flag) and every level of the profile."""
    state = state if state is not None else {}
    seen = state.get('argo_bgc_seen', [])
    seen_set = set(seen)
    profiles = argo_profiles_in_range(now, pos[1], pos[2], net, dataset=ARGO_BGC_DATASET)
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
    note_platform_types(state, 'argo_bgc', profiles)
    seen.extend(newly_seen)
    del seen[:-ARGO_SEEN_KEEP]
    state['argo_bgc_seen'] = seen
    state['argo_bgc_last_in_range'] = len(profiles)
    state['argo_bgc_last_new'] = len(new[:ARGO_BGC_MAX_NEW_PER_RUN])
    return out


# --- Surface drifters: NOAA OSMC ---------------------------------------------------------------------------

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


def drifter_fixes_in_range(now, lat, lon, net, radius_km=DRIFTER_RADIUS_KM, hours=DRIFTER_HOURS):
    """Drifter observations of the last `hours` within radius_km of the position: the OSMC rows plus distance_km, nearest first."""
    dlat = radius_km / 111.2
    dlon = min(180.0, radius_km / (111.2 * max(math.cos(math.radians(lat)), 0.05)))
    since = (now - dt.timedelta(hours=hours)).strftime('%Y-%m-%dT%H:%M:%SZ')
    found = {}
    for lo, hi in longitude_ranges(lon, dlon):
        q = (f'{DRIFTER_FIELDS}&platform_type="DRIFTING BUOYS"&time>={since}'
             f'&latitude>={lat - dlat:.3f}&latitude<={lat + dlat:.3f}&longitude>={lo:.3f}&longitude<={hi:.3f}')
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


def drifter_track(platform, now, net, hours=DRIFTER_TRACK_HOURS):
    """[(time, lat, lon)] of one drifter's observations in the last `hours`, oldest first."""
    since = (now - dt.timedelta(hours=hours)).strftime('%Y-%m-%dT%H:%M:%SZ')
    rows = osmc_rows(net, f'platform_code,time,latitude,longitude&platform_type="DRIFTING BUOYS"&platform_code="{platform}"'
                          f'&time>={since}')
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


def fetch_drifters(now, pos, net, state=None, **_):
    """Surface drifters (NOAA OSMC, GTS data) within DRIFTER_RADIUS_KM, one row per observation first seen in range. Most runs
    write nothing: there is often no drifter in range. A position that jumps away from the drifter's own track is dropped, and a
    temperature or pressure outside a sane range is left empty. No QC flags exist in this feed."""
    state = state if state is not None else {}
    seen = state.get('drifter_seen', [])
    seen_set = set(seen)
    fixes = drifter_fixes_in_range(now, pos[1], pos[2], net)
    new = [f for f in fixes if f"{f['platform_code']}:{f['time']}" not in seen_set]
    out, newly_seen = [], []           # the state changes only after every fix was handled: a failed run loses nothing
    dropped = 0
    tracks = {}
    for f in new:
        code = f['platform_code']
        if code not in tracks:
            if len(tracks) >= DRIFTER_MAX_TRACKS:
                continue                                  # the rest are looked at in the next run
            try:
                tracks[code] = drifter_track(code, now, net)
            except ProductError:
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
    state['drifter_seen'] = seen
    state['drifter_last_in_range'] = len({f['platform_code'] for f in fixes})
    state['drifter_last_new'] = len(out)
    if dropped:
        state.setdefault('notes', {})['drifters'] = f'{dropped} observation(s) dropped: position jumps away from the drifter\'s own track'
    return out


# --- Copernicus Marine (needs the copernicusmarine package, Python 3.10+, and the account in .env) ----------------------

CMEMS_WINDOW_DAYS = 6
CMEMS_ENV_PREFIXES = ('COPERNICUSMARINE_', 'EARTHDATA_', 'INFLUX_TOKEN')


def load_env_file(path, prefixes=CMEMS_ENV_PREFIXES):
    """Put the account lines of a .env file into the environment (values are never printed). Existing variables win."""
    try:
        with open(path) as f:
            lines = f.read().splitlines()
    except OSError:
        return 0
    n = 0
    for line in lines:
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        key = key.strip()
        if not key.startswith(prefixes) or key in os.environ:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in '\'"':
            value = value[1:-1]
        os.environ[key] = value
        n += 1
    return n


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


def fetch_currents_sea_level(now, pos, net, open_fn=None, **_):
    open_fn = open_fn or cmems_open
    variables = ['adt', 'sla', 'ugos', 'vgos']
    ds = open_fn(CURRENTS_DATASET, variables, pos[1], pos[2], now)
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


def fetch_chlorophyll_copernicus(now, pos, net, open_fn=None, **_):
    open_fn = open_fn or cmems_open
    ds = open_fn(CHL_CMEMS_DATASET, ['CHL'], pos[1], pos[2], now, days=10)
    valid, v, _units = cmems_latest_point(ds, ['CHL'], pos[1], pos[2])
    return [('chlorophyll_copernicus', CHL_CMEMS_COLUMNS,
             cmems_row(now, pos, valid, {'chlor_a_mg_m3': fnum(v['CHL'], 4)},
                       f'Copernicus Marine {CHL_CMEMS_DATASET} (multi-sensor)'))]


SST_OSTIA_DATASET = 'METOFFICE-GLO-SST-L4-NRT-OBS-SST-V2'
SST_OSTIA_COLUMNS = COMMON + ['product_valid_time_utc', 'product_age_days', 'sst_degC', 'sea_ice_fraction', 'source']


def fetch_sst_ostia(now, pos, net, open_fn=None, **_):
    open_fn = open_fn or cmems_open
    variables = ['analysed_sst', 'sea_ice_fraction']
    ds = open_fn(SST_OSTIA_DATASET, variables, pos[1], pos[2], now)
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


PRODUCTS = {'sea_ice': fetch_sea_ice, 'sst_mur': fetch_sst, 'chlorophyll_noaa20': fetch_ocean_colour, 'argo': fetch_argo,
            'argo_bgc': fetch_argo_bgc, 'drifters': fetch_drifters,
            'currents_sea_level': fetch_currents_sea_level, 'waves': fetch_waves,
            'chlorophyll_copernicus': fetch_chlorophyll_copernicus, 'sst_ostia': fetch_sst_ostia}


# ---------------------------------------------------------------------------------------------------------------------
# Writing

# Where each product's CSVs go under satellite_and_argo_data: one folder per data source (which is one interface of the ship's
# catalogue), a folder per product inside it, and the file-name prefix. The two Argo families share the argo folder.
FILES = {
    'sea_ice': ('bremen_amsr2/sea_ice', 'sea_ice'),
    'sst_mur': ('noaa_coastwatch/sst_mur', 'sst_mur'),
    'chlorophyll_noaa20': ('noaa_coastwatch/chlorophyll_noaa20', 'chlorophyll_noaa20'),
    'sst_ostia': ('copernicus_marine/sst_ostia', 'sst_ostia'),
    'chlorophyll_copernicus': ('copernicus_marine/chlorophyll_copernicus', 'chlorophyll_copernicus'),
    'currents_sea_level': ('copernicus_marine/currents_sea_level', 'currents_sea_level'),
    'waves': ('copernicus_marine/waves', 'waves'),
    'argo': ('argo', 'argo_profiles_nearby'),
    'argo_bgc': ('argo', 'argo_bgc_profiles_nearby'),
    'argo_levels': ('argo', 'argo_profile_levels_nearby'),
    'argo_bgc_levels': ('argo', 'argo_bgc_profile_levels_nearby'),
    'drifters': ('noaa_osmc/drifters', 'drifters_nearby'),
}


def day_file(folder, product, when):
    subdir, prefix = FILES.get(product, (product, product))
    return os.path.join(folder, subdir, f"{prefix}_{when.strftime('%Y-%m-%d')}.csv")


def append_rows(path, columns, rows):
    """Append rows to a CSV in one write (a full Argo profile is hundreds of rows; the share is a network drive)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    new = not os.path.exists(path) or os.path.getsize(path) == 0
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator='\n')
    if new:
        w.writerow(columns)
    for row in rows:
        w.writerow([row.get(c, '') for c in columns])
    with open(path, 'a', newline='') as f:
        f.write(buf.getvalue())


def append_row(path, columns, row):
    append_rows(path, columns, [row])


def write_readme(folder):
    path = os.path.join(folder, 'README.txt')
    if not os.path.exists(path):
        with open(path, 'w') as f:
            f.write(README)


def load_state(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_state(path, state):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(state, f, indent=1, sort_keys=True)
    os.replace(tmp, path)


def run(now, voyage, out_root, products, state, dry_run=False, cache_dir=CACHE_DIR, net=None, position_csv=None, influx=None):
    """Run the products once. Returns {product: 'ok: ...' | 'error: ...'}; with an `influx` writer the rows are also sent to
    InfluxDB (result key 'influx'; a failure there is reported and does not undo the CSV rows)."""
    voyage_dir = os.path.join(out_root, voyage)
    if not os.path.isdir(voyage_dir):
        raise NothingToDo(f'{voyage_dir} does not exist; not creating it')
    pos = read_position(position_csv or os.path.join(voyage_dir, POSITION_CSV), now)
    if state.get('voyage') != voyage:          # a new voyage lists the floats in range afresh, in its own folder
        for key in ('argo_seen', 'argo_bgc_seen', 'drifter_seen'):
            state[key] = []
        state['voyage'] = voyage
    folder = os.path.join(voyage_dir, OUT_DIRNAME)
    net = net or Net()
    status = state.setdefault('status', {})
    results = {}
    influx_lines = []
    for name in products:
        stamp = now.strftime('%Y-%m-%dT%H:%M:%SZ')
        started = time.monotonic()
        try:
            rows = PRODUCTS[name](now, pos, net, cache_dir=cache_dir, state=state)
        except ProductError as e:
            results[name] = f'error: {e}'
            status[name] = dict(status.get(name, {}), last_run=stamp, error=str(e)[:300],
                                seconds=round(time.monotonic() - started, 1))
            continue
        except Exception as e:             # one product's bug must not stop the others
            results[name] = f'error: {type(e).__name__}: {e}'
            status[name] = dict(status.get(name, {}), last_run=stamp, error=f'{type(e).__name__}: {e}'[:300],
                                seconds=round(time.monotonic() - started, 1))
            continue
        if influx is not None:
            influx_lines.extend(line for sub, _columns, row in rows if (line := sinflux.line_for_row(sub, row, voyage)))
        if not dry_run:
            batches = {}
            for sub, columns, row in rows:
                batches.setdefault((day_file(folder, sub, now), tuple(columns)), []).append(row)
            for (path, columns), batch in batches.items():
                append_rows(path, list(columns), batch)
            if rows:
                write_readme(folder)
        note = state.get('notes', {}).pop(name, None)
        results[name] = f'ok: {len(rows)} row(s)' + (f' [{note}]' if note else '')
        status[name] = {'last_run': stamp, 'last_success': stamp, 'error': None,
                        'seconds': round(time.monotonic() - started, 1)}
        if dry_run:
            shown = {}
            for sub, columns, row in rows:
                shown[sub] = shown.get(sub, 0) + 1
                if shown[sub] <= 3:            # a full Argo profile is hundreds of rows
                    print(sub, json.dumps({c: row.get(c, '') for c in columns}))
            for sub, n in shown.items():
                if n > 3:
                    print(f'{sub}: ... {n - 3} more row(s)')
    if influx is not None and influx_lines:
        started = time.monotonic()
        stamp = now.strftime('%Y-%m-%dT%H:%M:%SZ')
        if dry_run:
            results['influx'] = f'{len(influx_lines)} point(s) would be written'
        else:
            try:
                results['influx'] = f'ok: {influx.write(influx_lines)} point(s)'
                status['influx'] = {'last_run': stamp, 'last_success': stamp, 'error': None,
                                    'seconds': round(time.monotonic() - started, 1)}
            except sinflux.InfluxError as e:
                results['influx'] = f'error: {e}'
                status['influx'] = dict(status.get('influx', {}), last_run=stamp, error=str(e)[:300],
                                        seconds=round(time.monotonic() - started, 1))
    return results


def influx_backfill(voyage, out_root, influx, dry_run=False):
    """Send every sidecar CSV already in the voyage folder to InfluxDB (after a lost bucket, or for files older than the writer)."""
    folder = os.path.join(out_root, voyage, OUT_DIRNAME)
    lines = sinflux.backfill_lines(folder, voyage, FILES)
    if dry_run:
        return f'{len(lines)} point(s) from {folder} would be written'
    return f'{influx.write(lines)} point(s) from {folder} written'


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--voyage', help='voyage ID (default: OpenVDM getCruiseID)')
    ap.add_argument('--out-root', default=VOYAGE_ROOT, help='folder holding the voyage folders')
    ap.add_argument('--position-csv', help='read the ship position from this file instead of the voyage folder')
    ap.add_argument('--products', default=','.join(PRODUCTS), help='comma-separated: ' + ','.join(PRODUCTS))
    ap.add_argument('--env-file', default=ENV_FILE, help='.env holding the Copernicus/Earthdata accounts')
    ap.add_argument('--skip-voyages', default='',
                    help='comma-separated voyage IDs to leave alone: the job does nothing while OpenVDM reports one of them')
    ap.add_argument('--state-file', default=STATE_FILE)
    ap.add_argument('--cache-dir', default=CACHE_DIR)
    ap.add_argument('--no-influx', action='store_true', help='do not write to InfluxDB')
    ap.add_argument('--influx-backfill', action='store_true',
                    help='send the sidecar CSVs already in the voyage folder to InfluxDB and stop (no fetching)')
    ap.add_argument('--dry-run', action='store_true',
                    help='fetch and print the rows; write no CSV and no state (downloads still go to the cache)')
    ap.add_argument('--now', help='UTC time to use instead of the clock, YYYY-MM-DDTHH:MM:SSZ (testing)')
    a = ap.parse_args(argv)

    now = parse_time(a.now) if a.now else dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    names = [p.strip() for p in a.products.split(',') if p.strip()]
    unknown = [p for p in names if p not in PRODUCTS]
    if unknown:
        ap.error(f'unknown product(s): {unknown}')
    load_env_file(a.env_file)
    influx = None if a.no_influx else sinflux.from_environment()
    if a.influx_backfill:
        try:
            voyage = a.voyage or current_voyage()
            if influx is None and not a.dry_run:
                raise RuntimeError('INFLUX_TOKEN is not set (or --no-influx was given)')
            print(f'satellite and argo sidecars {voyage}: ' + influx_backfill(voyage, a.out_root, influx, a.dry_run))
            return 0
        except (RuntimeError, requests.RequestException, sinflux.InfluxError) as e:
            print(f'satellite and argo sidecars: influx backfill failed: {e}')
            return 1
    state = load_state(a.state_file)
    net = Net()
    try:
        voyage = a.voyage or current_voyage()
        if voyage in [v.strip() for v in a.skip_voyages.split(',') if v.strip()]:
            print(f'satellite and argo sidecars {voyage}: this voyage is skipped (--skip-voyages), nothing written')
            return 0
        results = run(now, voyage, a.out_root, names, state, dry_run=a.dry_run, cache_dir=a.cache_dir, net=net,
                      position_csv=a.position_csv, influx=influx)
    except NothingToDo as e:
        print(f'satellite and argo sidecars: nothing to do yet: {e}')
        return 0
    except (NoPosition, RuntimeError, requests.RequestException) as e:
        print(f'satellite and argo sidecars: nothing written: {e}')
        return 1
    if not a.dry_run:
        save_state(a.state_file, state)
    print(f"satellite and argo sidecars {voyage}: " + '; '.join(f'{k} {v}' for k, v in results.items())
          + f'; downloaded {net.bytes / 1024:.0f} KB (not counting the Copernicus tool)')
    return 0 if any(v.startswith('ok') for k, v in results.items() if k != 'influx') else 1


if __name__ == '__main__':
    sys.exit(main())
