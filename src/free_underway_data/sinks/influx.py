"""InfluxDB output of the satellite, model and Argo rows, so a dashboard can put them beside the ship's own instruments.

Used by the runner: every row it writes to a CSV is also turned into one InfluxDB line here. The CSV files stay the record; the
same function turns any existing CSV back into points (the `backfill` command), so a lost or changed bucket can be refilled from
the files and a re-run is harmless (a point with the same measurement, tags and time is overwritten by identical values).

Layout (the bucket and org come from the configuration; the bucket defaults to satellite_context):
  * the position-sampled products (sea_ice, sst_mur, sst_ostia, chlorophyll_noaa20, chlorophyll_copernicus, currents_sea_level, waves)
    are one measurement each, stamped with the time of the ship position they were sampled at, so they overlay the ship's sensors;
    tags voyage and dataset (sea_ice: asi-AMSR2-s3125-v5.4 for the Antarctic grid, asi-AMSR2-n3125-v5.4 for a row whose source says
    "(Arctic grid)"); fields are the CSV's numbers, the product age and the ship position, plus the product's valid time as text;
  * Argo is stamped with the time of the profile: argo_profiles and argo_bgc_profiles hold one point per profile (summary), argo_levels
    and argo_bgc_levels one point per level (the time is the profile time plus the pressure in microseconds-of-a-dbar, 1 dbar = 1 us,
    so levels of a profile do not overwrite each other); tags voyage, platform_number, data_mode (and platform_type, wmo_inst_type on
    the profile points); cycle_number is a field, not a tag, to keep the number of series down. An argo_profiles point also has
    temp_adjusted_degC, psal_adjusted_psu, temp_adjusted_qc and psal_adjusted_qc, from the same level as its raw temp_degC and
    psal_psu; they are left out for a real-time-mode float (the profile CSV does not hold them, the levels CSV does);
    an argo_bgc_profiles point also has, for each sensor, the adjusted value and flag from the same level as the raw value
    (doxy_adjusted_umol_kg, doxy_adjusted_qc and so on) and the adjusted temperature and salinity with their flags; no CSV holds
    these, so only a run that writes to InfluxDB (a live `run`, or `history --influx` for a past voyage) can add them and `backfill` cannot rebuild them;
  * drifters (NOAA OSMC surface drifting buoys) are one point per observation, stamped with the observation time, tag platform_code.
An empty CSV field is left out of the point (no value is not a zero). Field types are fixed per column so a re-run cannot clash.
"""
import datetime as dt
import math
import os

import requests

from ..sources import argo, bremen, coastwatch, copernicus, osmc
from ..util import read_csv_rows
from ._lineproto import escape_tag

BATCH = 5000

ARCTIC_SEA_ICE_DATASET = bremen.SEA_ICE_DATASETS['arctic']      # the Antarctic dataset is the SPEC default
SHIP = ['ship_latitude', 'ship_longitude', 'product_age_days']
# product -> measurement, time column, tags (CSV columns), constant tags, float fields, int fields, string fields
SPEC = {
    'sea_ice': dict(measurement='sea_ice', time='ship_time_utc', tags=[], const={'dataset': bremen.SEA_ICE_DATASETS['antarctic']},
                    floats=SHIP + ['sea_ice_concentration_pct', 'sea_ice_concentration_3x3_mean_pct', 'ice_edge_distance_km'],
                    ints=[], strings=['product_valid_date']),
    'sst_mur': dict(measurement='sst_mur', time='ship_time_utc', tags=[], const={'dataset': coastwatch.SST_DATASET},
                    floats=SHIP + ['sst_degC', 'sst_box_mean_degC', 'sea_ice_fraction'], ints=['box_cells'],
                    strings=['product_valid_time_utc']),
    'sst_ostia': dict(measurement='sst_ostia', time='ship_time_utc', tags=[],
                      const={'dataset': copernicus.SST_OSTIA_DATASET}, floats=SHIP + ['sst_degC', 'sea_ice_fraction'],
                      ints=[], strings=['product_valid_time_utc']),
    'chlorophyll_noaa20': dict(measurement='chlorophyll_noaa20', time='ship_time_utc', tags=[],
                               const={'dataset': coastwatch.CHL_DATASET},
                               floats=SHIP + ['chlor_a_mg_m3', 'chlor_a_box_mean_mg_m3', 'chlor_a_box_valid_fraction'],
                               ints=['box_cells'], strings=['product_valid_time_utc']),
    'chlorophyll_copernicus': dict(measurement='chlorophyll_copernicus', time='ship_time_utc', tags=[],
                                   const={'dataset': copernicus.CHL_CMEMS_DATASET},
                                   floats=SHIP + ['chlor_a_mg_m3'], ints=[], strings=['product_valid_time_utc']),
    'currents_sea_level': dict(measurement='currents_sea_level', time='ship_time_utc', tags=[],
                               const={'dataset': copernicus.CURRENTS_DATASET},
                               floats=SHIP + ['adt_m', 'sla_m', 'ugos_m_s', 'vgos_m_s', 'geostrophic_speed_m_s',
                                              'geostrophic_direction_to_deg'], ints=[], strings=['product_valid_time_utc']),
    'waves': dict(measurement='waves', time='ship_time_utc', tags=[], const={'dataset': copernicus.WAVES_DATASET},
                  floats=SHIP + ['sig_wave_height_m', 'mean_wave_direction_from_deg'], ints=[],
                  strings=['product_valid_time_utc']),
}
ARGO_CORE_QC = ['pres_qc', 'temp_qc', 'psal_qc', 'pres_adjusted_qc', 'temp_adjusted_qc', 'psal_adjusted_qc']
BGC_VALUES = ['doxy_umol_kg', 'nitrate_umol_kg', 'ph_total', 'chla_mg_m3', 'bbp700_per_m', 'downwelling_par_umol_quanta_m2_s']
BGC_QC = ['doxy_qc', 'nitrate_qc', 'ph_qc', 'chla_qc', 'bbp700_qc', 'par_qc']
BGC_ADJ_VALUES = ['doxy_adjusted_umol_kg', 'nitrate_adjusted_umol_kg', 'ph_adjusted_total', 'chla_adjusted_mg_m3',
                  'bbp700_adjusted_per_m', 'downwelling_par_adjusted_umol_quanta_m2_s', 'temp_adjusted_degC', 'psal_adjusted_psu']
BGC_ADJ_QC = ['doxy_adjusted_qc', 'nitrate_adjusted_qc', 'ph_adjusted_qc', 'chla_adjusted_qc', 'bbp700_adjusted_qc',
              'par_adjusted_qc', 'temp_adjusted_qc', 'psal_adjusted_qc']      # the profile point only, written by a live run only
PROFILE_GEOMETRY = ['profile_latitude', 'profile_longitude', 'distance_km']
SPEC.update({
    'argo': dict(measurement='argo_profiles', time='profile_time_utc',
                 tags=['platform_number', 'platform_type', 'wmo_inst_type', 'data_mode'], const={'dataset': argo.ARGO_CORE_DATASET},
                 floats=PROFILE_GEOMETRY + ['pres_dbar', 'temp_degC', 'psal_psu', 'temp_adjusted_degC', 'psal_adjusted_psu'],
                 ints=['cycle_number'], lag=True,
                 strings=['temp_qc', 'psal_qc', 'first_seen_utc', 'temp_adjusted_qc', 'psal_adjusted_qc']),
    'argo_levels': dict(measurement='argo_levels', time='profile_time_utc', level_pressure='pres_dbar',
                        tags=['platform_number', 'data_mode'], const={'dataset': argo.ARGO_CORE_DATASET},
                        floats=['pres_dbar', 'temp_degC', 'psal_psu', 'pres_adjusted_dbar', 'temp_adjusted_degC',
                                'psal_adjusted_psu'], ints=['cycle_number'], strings=ARGO_CORE_QC),
    'argo_bgc': dict(measurement='argo_bgc_profiles', time='profile_time_utc',
                     tags=['platform_number', 'platform_type', 'wmo_inst_type'], const={'dataset': argo.ARGO_BGC_DATASET},
                     floats=PROFILE_GEOMETRY + ['pres_dbar', 'temp_degC', 'psal_psu'] + BGC_VALUES + BGC_ADJ_VALUES,
                     ints=['cycle_number'], lag=True, strings=['temp_qc', 'psal_qc', 'first_seen_utc'] + BGC_QC + BGC_ADJ_QC),
    'argo_bgc_levels': dict(measurement='argo_bgc_levels', time='profile_time_utc', level_pressure='pres_dbar',
                            tags=['platform_number'], const={'dataset': argo.ARGO_BGC_DATASET},
                            floats=['pres_dbar', 'temp_degC', 'psal_psu'] + BGC_VALUES, ints=['cycle_number'],
                            strings=['pres_qc', 'temp_qc', 'psal_qc'] + BGC_QC),
    'drifters': dict(measurement='drifters', time='obs_time_utc', tags=['platform_code'], const={'dataset': osmc.OSMC_DATASET},
                     floats=['latitude', 'longitude', 'distance_km', 'obs_age_hours', 'observation_depth_m', 'sst_degC',
                             'slp_hPa', 'ship_latitude', 'ship_longitude'], ints=[], lag=True, strings=['first_seen_utc', 'country']),
})


class InfluxError(Exception):
    """The write to InfluxDB failed (reported by the job; the CSV files are already written)."""


def time_ns(text):
    """'2026-11-27T23:20:00Z' -> nanoseconds since the epoch, or None if it is not a time."""
    try:
        t = dt.datetime.strptime(text, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)
    except (TypeError, ValueError):
        return None
    return int(t.timestamp()) * 1_000_000_000


def _float(text):
    try:
        v = float(text)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def lag_from_ship_hours(ship_time, observed_time):
    """Hours from the observation (Argo profile, drifter fix) to the ship's position fix: positive when the observation is older than
    the fix, negative when it is later; None when either time is missing. Worked out from two CSV columns, so `backfill` gives the
    same value. With `distance_km` it says how close in space and time a float or buoy is to the ship."""
    a, b = time_ns(ship_time), time_ns(observed_time)
    return None if a is None or b is None else round((a - b) / 3.6e12, 2)


def _string(text):
    return '"' + str(text).replace('\\', '\\\\').replace('"', '\\"') + '"'


def line_for_row(product, row, voyage):
    """One InfluxDB line for a sidecar CSV row, or None when the row has no time or no value to store."""
    spec = SPEC.get(product)
    if spec is None:
        return None
    ns = time_ns(row.get(spec['time']))
    if ns is None:
        return None
    if spec.get('level_pressure'):
        pres = _float(row.get(spec['level_pressure']))
        if pres is None:
            return None
        ns += int(round(pres * 1000))          # 1 dbar = 1 microsecond: distinct, ordered, and the same on every re-run
    tags = {'voyage': voyage, **spec['const']}
    if product == 'sea_ice' and (row.get('source') or '').strip().endswith('(Arctic grid)'):
        tags['dataset'] = ARCTIC_SEA_ICE_DATASET            # the CSV's source text names the grid the row was read from
    for t in spec['tags']:
        if row.get(t, '') != '':
            tags[t] = row[t]
    fields = []
    for name in spec['floats']:
        v = _float(row.get(name))
        if v is not None:
            fields.append(f'{name}={v!r}')
    if spec.get('lag'):
        lag = lag_from_ship_hours(row.get('ship_time_utc'), row.get(spec['time']))
        if lag is not None:
            fields.append(f'lag_from_ship_hours={lag!r}')
    for name in spec['ints']:
        v = _float(row.get(name))
        if v is not None:
            fields.append(f'{name}={int(v)}i')
    for name in spec['strings']:
        s = (row.get(name) or '').strip()
        if s:
            fields.append(f'{name}={_string(s)}')
    if spec['time'] == 'ship_time_utc' and not any(f.split('=', 1)[0] in spec['floats'] and f.split('=', 1)[0] not in SHIP
                                                  for f in fields):
        return None                            # the product has no value at the ship (land, ice, cloud): no point, not a zero
    tag_text = ','.join(f'{escape_tag(k)}={escape_tag(v)}' for k, v in tags.items())
    return f"{spec['measurement']},{tag_text} {','.join(fields)} {ns}"


def lines_for_rows(product, rows, voyage):
    out = [line_for_row(product, r, voyage) for r in rows]
    return [x for x in out if x]


class Influx:
    """Writes line protocol to InfluxDB 2. The token is never part of an error message."""

    def __init__(self, url, org, bucket, token, post=requests.post, timeout=30):
        self.url, self.org, self.bucket, self.token, self.post, self.timeout = url.rstrip('/'), org, bucket, token, post, timeout

    def write(self, lines):
        written = 0
        for i in range(0, len(lines), BATCH):
            chunk = lines[i:i + BATCH]
            try:
                r = self.post(f'{self.url}/api/v2/write', params={'org': self.org, 'bucket': self.bucket, 'precision': 'ns'},
                              headers={'Authorization': f'Token {self.token}', 'Content-Type': 'text/plain; charset=utf-8'},
                              data=('\n'.join(chunk) + '\n').encode('utf-8'), timeout=self.timeout)
            except requests.RequestException as e:
                raise InfluxError(f'{self.url}: {type(e).__name__}') from None
            if r.status_code != 204:
                raise InfluxError(f'{self.url} bucket {self.bucket}: HTTP {r.status_code}: {r.text.strip()[:200]}')
            written += len(chunk)
        return written


def from_config(cfg, environ=os.environ, post=requests.post):
    """An Influx writer from the `output.influx` config block, or None when it is off or the token variable is empty."""
    if not cfg.get("enabled"):
        return None
    token = environ.get(cfg.get("token_env", "INFLUX_TOKEN"))
    if not token:
        return None
    return Influx(cfg["url"], cfg["org"], cfg.get("bucket", "satellite_context"), token, post)


class Lines(list):
    """The lines of a backfill; `.malformed` counts the CSV rows left out because they were cut off or had extra cells."""
    malformed = 0


# levels-file column -> decimals of the profile row (None for text); the profile row has 3 decimals, the levels file 4
ADJUSTED_FROM_LEVEL = {'temp_adjusted_degC': 3, 'temp_adjusted_qc': None, 'psal_adjusted_psu': 3, 'psal_adjusted_qc': None}


def _csv_files(folder, subdir, prefix):
    d = os.path.join(folder, subdir)
    if not os.path.isdir(d):
        return []
    return [os.path.join(d, n) for n in sorted(os.listdir(d))
            if n.startswith(prefix + '_') and n.endswith('.csv') and n[len(prefix) + 1:-4].count('-') == 2]


def _rounded(text, digits):
    """The text the live profile row has: the levels file holds 4 decimals, the profile row 3 (as `fnum` writes them)."""
    v = _float(text)
    if v is None:
        return ''
    s = f'{v:.{digits}f}'
    return s.rstrip('0').rstrip('.') if '.' in s else s


def argo_adjusted_by_profile(folder, subdir, prefix):
    """{(platform_number, cycle_number, profile_time_utc): the four adjusted fields} from the argo_levels CSV files: the values at the
    shallowest level that has a temperature, only when that level is within 15 dbar (the level the profile row's raw values are from)."""
    out, done = {}, set()
    for path in _csv_files(folder, subdir, prefix):
        with open(path, newline='') as f:
            for r in read_csv_rows(f):
                key = (r.get('platform_number'), r.get('cycle_number'), r.get('profile_time_utc'))
                if key in done or _float(r.get('temp_degC')) is None:
                    continue                    # levels are written shallowest first: the first one with a temperature is the level
                done.add(key)
                pres = _float(r.get('pres_dbar'))
                if pres is not None and pres > argo.NEAR_SURFACE_DBAR:
                    continue
                out[key] = {col: (r.get(col) or '').strip() if digits is None else _rounded(r.get(col), digits)
                            for col, digits in ADJUSTED_FROM_LEVEL.items()}
    return out


def backfill_lines(folder, voyage, files):
    """Lines for every sidecar CSV already in the voyage's satellite_and_argo_data folder. files: {product: (subdir, prefix)}.
    The argo profile lines also get the adjusted values, taken from the argo_levels CSV files (the profile CSV does not hold them),
    so a backfilled point is the same as the one the run wrote."""
    lines = Lines()
    adjusted = argo_adjusted_by_profile(folder, *files['argo_levels']) if 'argo_levels' in files else {}
    for product, (subdir, prefix) in files.items():
        for path in _csv_files(folder, subdir, prefix):
            with open(path, newline='') as f:
                rows = read_csv_rows(f)
            lines.malformed += rows.malformed           # a cut-off row is left out, not sent as a partial point
            if product == 'argo':
                rows = [dict(r, **adjusted.get((r.get('platform_number'), r.get('cycle_number'), r.get('profile_time_utc')), {}))
                        for r in rows]
            lines.extend(lines_for_rows(product, rows, voyage))
    return lines
