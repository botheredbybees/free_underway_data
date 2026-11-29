"""The InfluxDB sink: line protocol, writer, backfill and its use by the runner. Nothing here touches the network:
the writer gets a fake post."""
import datetime as dt
import os

import pytest
import requests

from free_underway_data import registry
from free_underway_data.accounts import load_env_file
from free_underway_data.position import make_position_reader
from free_underway_data.registry import FILES
from free_underway_data.runner import run
from free_underway_data.sinks import influx as si
from free_underway_data.sinks._lineproto import escape_tag
from free_underway_data.sources.osmc import DRIFTER_COLUMNS
from free_underway_data.writer import append_rows, day_file

LEGACY_CSV = {"source": "csv", "path": "{voyage_dir}/underwaymerger/uwy_data_1min_resolution.csv",
              "columns": {"time": "_time", "latitude": "latitude-[deg]", "longitude": "longitude-[deg]"},
              "time_format": "%Y-%m-%d %H:%M", "max_age_hours": 3.0}
POSITION = make_position_reader(LEGACY_CSV)
OUT_DIRNAME = "satellite_and_argo_data"

UTC = dt.timezone.utc
NOW = dt.datetime(2026, 11, 27, 23, 25, tzinfo=UTC)
SHIP_NS = int(dt.datetime(2026, 11, 27, 23, 20, tzinfo=UTC).timestamp()) * 1_000_000_000
PROFILE_NS = int(dt.datetime(2026, 11, 26, 13, 37, 20, tzinfo=UTC).timestamp()) * 1_000_000_000


def parse(line):
    """measurement, {tags}, {fields as text}, ns from a line (our values never contain a space outside a quoted string)."""
    head, rest = line.split(' ', 1)
    fields_text, ns = rest.rsplit(' ', 1)
    measurement, *tag_items = head.split(',')
    tags = dict(t.split('=', 1) for t in tag_items)
    fields = {}
    for part in fields_text.split(','):
        k, v = part.split('=', 1)
        fields[k] = v
    return measurement, tags, fields, int(ns)


SEA_ICE = {'run_time_utc': '2026-11-27T23:24:02Z', 'ship_time_utc': '2026-11-27T23:20:00Z', 'ship_latitude': '-42.88302',
           'ship_longitude': '147.34356', 'product_valid_date': '2026-11-26', 'product_age_days': '1.98',
           'sea_ice_concentration_pct': '', 'sea_ice_concentration_3x3_mean_pct': '', 'ice_edge_distance_km': '2249.9',
           'source': 'Bremen AMSR2 3.125 km v5.4'}


def test_position_product_line():
    m, tags, fields, ns = parse(si.line_for_row('sea_ice', SEA_ICE, '202627VSATs'))
    assert m == 'sea_ice' and ns == SHIP_NS
    assert tags == {'voyage': '202627VSATs', 'dataset': 'asi-AMSR2-s3125-v5.4'}
    assert fields['ice_edge_distance_km'] == '2249.9' and fields['ship_latitude'] == '-42.88302'
    assert fields['product_valid_date'] == '"2026-11-26"' and fields['product_age_days'] == '1.98'
    assert 'sea_ice_concentration_pct' not in fields          # empty in the CSV: left out, not written as 0


def test_a_position_product_with_no_value_at_the_ship_is_not_stored():
    row = {'ship_time_utc': '2026-11-27T23:20:00Z', 'ship_latitude': '-42.88', 'ship_longitude': '147.34',
           'product_valid_time_utc': '2026-11-27T21:00:00Z', 'product_age_days': '0.1', 'sig_wave_height_m': '',
           'mean_wave_direction_from_deg': ''}
    assert si.line_for_row('waves', row, '202627VSATs') is None
    row['sig_wave_height_m'] = '1.2'
    assert 'sig_wave_height_m=1.2' in si.line_for_row('waves', row, '202627VSATs')


def test_int_and_string_fields_have_their_line_protocol_types():
    row = {'ship_time_utc': '2026-11-27T23:20:00Z', 'ship_latitude': '-42.9', 'ship_longitude': '147.3', 'product_age_days': '1.5',
           'product_valid_time_utc': '2026-11-26T09:00:00Z', 'sst_degC': '16.144', 'box_cells': '121'}
    _, _, fields, _ = parse(si.line_for_row('sst_mur', row, 'V'))
    assert fields['box_cells'] == '121i' and fields['sst_degC'] == '16.144' and fields['product_valid_time_utc'] == '"2026-11-26T09:00:00Z"'


def test_strings_and_tags_are_escaped():
    row = {'profile_time_utc': '2026-11-26T13:37:20Z', 'platform_number': '59 05,5=8', 'cycle_number': '104', 'pres_dbar': '1',
           'temp_degC': '2', 'temp_qc': 'a"b\\c'}
    line = si.line_for_row('argo', row, 'V')
    assert 'platform_number=59\\ 05\\,5\\=8' in line
    assert 'temp_qc="a\\"b\\\\c"' in line


def test_unknown_product_and_a_row_without_a_time_give_no_line():
    assert si.line_for_row('nope', SEA_ICE, 'V') is None
    assert si.line_for_row('sea_ice', dict(SEA_ICE, ship_time_utc=''), 'V') is None
    assert si.line_for_row('sea_ice', dict(SEA_ICE, ship_time_utc='yesterday'), 'V') is None


ARGO = {'first_seen_utc': '2026-11-27T23:24:02Z', 'platform_number': '5905558', 'cycle_number': '104',
        'profile_time_utc': '2026-11-26T13:37:20Z', 'profile_age_days': '1.41', 'profile_latitude': '-44.13213',
        'profile_longitude': '148.56506', 'distance_km': '170.3', 'platform_type': 'ARVOR', 'wmo_inst_type': '844',
        'data_mode': 'A', 'pres_dbar': '0.3', 'temp_degC': '15.718', 'temp_qc': '1', 'psal_psu': '34.968', 'psal_qc': '1'}


def test_argo_profile_line_is_stamped_with_the_profile_time():
    m, tags, fields, ns = parse(si.line_for_row('argo', ARGO, '202627VSATs'))
    assert m == 'argo_profiles' and ns == PROFILE_NS
    assert tags == {'voyage': '202627VSATs', 'dataset': 'ArgoFloats', 'platform_number': '5905558', 'platform_type': 'ARVOR',
                    'wmo_inst_type': '844', 'data_mode': 'A'}
    assert fields['cycle_number'] == '104i' and fields['temp_degC'] == '15.718' and fields['temp_qc'] == '"1"'
    assert fields['distance_km'] == '170.3' and fields['first_seen_utc'] == '"2026-11-27T23:24:02Z"'


def test_argo_levels_do_not_overwrite_each_other():
    base = {'platform_number': '5905558', 'cycle_number': '104', 'profile_time_utc': '2026-11-26T13:37:20Z', 'data_mode': 'A'}
    lines = si.lines_for_rows('argo_levels', [dict(base, pres_dbar='0.3', temp_degC='15.7'), dict(base, pres_dbar='1.5', temp_degC='15.5'),
                                              dict(base, pres_dbar='1952.2', temp_degC='2.4', temp_qc='1')], 'V')
    ns = [parse(l)[3] for l in lines]
    assert ns == [PROFILE_NS + 300, PROFILE_NS + 1500, PROFILE_NS + 1952200] and len(set(ns)) == 3
    assert parse(lines[0])[0] == 'argo_levels' and 'cycle_number' not in parse(lines[0])[1]
    assert si.line_for_row('argo_levels', dict(base, temp_degC='15.7'), 'V') is None          # no pressure: no level


def test_bgc_levels_keep_every_sensor_value_and_its_flag():
    row = {'platform_number': '5907054', 'cycle_number': '96', 'profile_time_utc': '2026-11-26T05:00:00Z', 'pres_dbar': '7.76',
           'temp_degC': '8.5965', 'doxy_umol_kg': '275.09', 'doxy_qc': '3', 'ph_total': '40.5', 'ph_qc': '4',
           'downwelling_par_umol_quanta_m2_s': '', 'par_qc': ''}
    _, _, fields, _ = parse(si.line_for_row('argo_bgc_levels', row, 'V'))
    assert fields['doxy_umol_kg'] == '275.09' and fields['doxy_qc'] == '"3"' and fields['ph_qc'] == '"4"'
    assert 'downwelling_par_umol_quanta_m2_s' not in fields and 'par_qc' not in fields


class FakePost:
    def __init__(self, status=204, text='', exc=None):
        self.calls, self.status, self.text, self.exc = [], status, text, exc

    def __call__(self, url, params=None, headers=None, data=None, timeout=None):
        if self.exc:
            raise self.exc
        self.calls.append((url, params, headers, data))
        return type('R', (), {'status_code': self.status, 'text': self.text})()


def test_write_sends_batches_to_the_bucket_and_counts_the_points(monkeypatch):
    monkeypatch.setattr(si, 'BATCH', 2)
    post = FakePost()
    n = si.Influx('http://x:8086/', 'AADC', 'satellite_context', 'SECRET', post).write(['a', 'b', 'c'])
    assert n == 3 and len(post.calls) == 2
    url, params, headers, data = post.calls[0]
    assert url == 'http://x:8086/api/v2/write' and params == {'org': 'AADC', 'bucket': 'satellite_context', 'precision': 'ns'}
    assert data == b'a\nb\n' and post.calls[1][3] == b'c\n'


def test_write_errors_never_contain_the_token():
    for post in (FakePost(status=404, text='bucket not found'), FakePost(exc=requests.ConnectionError('SECRET refused'))):
        with pytest.raises(si.InfluxError) as e:
            si.Influx('http://x:8086', 'AADC', 'b', 'SECRET', post).write(['a'])
        assert 'SECRET' not in str(e.value)
    with pytest.raises(si.InfluxError, match='404'):
        si.Influx('http://x:8086', 'AADC', 'b', 'SECRET', FakePost(status=404, text='bucket not found')).write(['a'])


def make_voyage(tmp_path, voyage='202627VSATs'):
    v = tmp_path / voyage
    (v / 'underwaymerger').mkdir(parents=True)
    (v / 'underwaymerger' / 'uwy_data_1min_resolution.csv').write_text(
        '_time,latitude-[deg],longitude-[deg]\n2026-11-27 23:20,-42.88302,147.34356\n')
    return v


class FakeInflux:
    def __init__(self, fail=None):
        self.lines, self.fail = [], fail

    def write(self, lines):
        if self.fail:
            raise si.InfluxError(self.fail)
        self.lines.extend(lines)
        return len(lines)


def waves_product(now, pos, net, **k):
    row = dict(SEA_ICE, sig_wave_height_m='1.2', mean_wave_direction_from_deg='159', product_valid_time_utc='2026-11-27T18:00:00Z')
    return [('waves', ['ship_time_utc', 'sig_wave_height_m'], row)]


def test_run_writes_the_csv_and_the_points(tmp_path, monkeypatch):
    vdir = make_voyage(tmp_path)
    monkeypatch.setattr(registry, 'PRODUCTS', {'waves': waves_product})
    influx = FakeInflux()
    res = run(NOW, '202627VSATs', str(tmp_path), ['waves'], {}, influx=influx, position=POSITION)
    assert res['waves'].startswith('ok') and res['influx'] == 'ok: 1 point(s)'
    assert parse(influx.lines[0])[0] == 'waves' and 'sig_wave_height_m=1.2' in influx.lines[0]
    assert (vdir / OUT_DIRNAME / 'copernicus_marine' / 'waves').exists()


def test_an_influx_failure_is_reported_and_keeps_the_csv_rows(tmp_path, monkeypatch):
    vdir = make_voyage(tmp_path)
    monkeypatch.setattr(registry, 'PRODUCTS', {'waves': waves_product})
    state = {}
    res = run(NOW, '202627VSATs', str(tmp_path), ['waves'], state, influx=FakeInflux(fail='bucket gone'), position=POSITION)
    assert res['waves'].startswith('ok') and res['influx'] == 'error: bucket gone'
    assert state['status']['influx']['error'] == 'bucket gone'
    assert list((vdir / OUT_DIRNAME / 'copernicus_marine' / 'waves').glob('*.csv'))


def test_dry_run_counts_the_points_and_writes_none(tmp_path, monkeypatch):
    make_voyage(tmp_path)
    monkeypatch.setattr(registry, 'PRODUCTS', {'waves': waves_product})
    influx = FakeInflux()
    res = run(NOW, '202627VSATs', str(tmp_path), ['waves'], {}, dry_run=True, influx=influx, position=POSITION)
    assert res['influx'] == '1 point(s) would be written' and influx.lines == []


def test_without_a_writer_nothing_changes(tmp_path, monkeypatch):
    make_voyage(tmp_path)
    monkeypatch.setattr(registry, 'PRODUCTS', {'waves': waves_product})
    assert 'influx' not in run(NOW, '202627VSATs', str(tmp_path), ['waves'], {}, position=POSITION)


def test_the_token_line_of_the_env_file_is_loaded_and_other_influx_lines_are_not(tmp_path, monkeypatch):
    env = tmp_path / '.env'
    env.write_text("INFLUX_TOKEN='tok'\nINFLUX_URL=http://elsewhere\nS3_SECRET_KEY=nope\n")
    for k in ('INFLUX_TOKEN', 'INFLUX_URL', 'S3_SECRET_KEY'):
        monkeypatch.delenv(k, raising=False)
    load_env_file(str(env))
    assert os.environ.get('INFLUX_TOKEN') == 'tok' and 'INFLUX_URL' not in os.environ and 'S3_SECRET_KEY' not in os.environ


DRIFTER = {'first_seen_utc': '2026-11-27T20:25:00Z', 'ship_time_utc': '2026-11-27T19:18:00Z', 'ship_latitude': '-43.26912',
           'ship_longitude': '147.56167', 'platform_code': '4804064', 'obs_time_utc': '2026-11-27T18:00:00Z', 'obs_age_hours': '2.4',
           'latitude': '-44.01', 'longitude': '148.31', 'distance_km': '90.5', 'observation_depth_m': '0', 'sst_degC': '15.3',
           'slp_hPa': '', 'country': 'UNITED STATES', 'source': 'NOAA OSMC ERDDAP OSMC_flattened (GTS drifting buoys)'}


def test_drifter_line_is_stamped_with_the_observation_time_and_tagged_by_buoy():
    m, tags, fields, ns = parse(si.line_for_row('drifters', DRIFTER, '202627VSATs'))
    assert m == 'drifters' and ns == int(dt.datetime(2026, 11, 27, 18, 0, tzinfo=UTC).timestamp()) * 1_000_000_000
    assert tags == {'voyage': '202627VSATs', 'dataset': 'OSMC_flattened', 'platform_code': '4804064'}
    assert fields['sst_degC'] == '15.3' and fields['latitude'] == '-44.01' and fields['distance_km'] == '90.5'
    assert fields['country'] == '"UNITED STATES"' and 'slp_hPa' not in fields


def test_drifters_are_in_the_backfill(tmp_path):
    vdir = make_voyage(tmp_path)
    folder = str(vdir / OUT_DIRNAME)
    append_rows(day_file(folder, 'drifters', NOW), DRIFTER_COLUMNS, [DRIFTER])
    lines = si.backfill_lines(folder, '202627VSATs', FILES)
    assert [parse(l)[0] for l in lines] == ['drifters']


def test_from_config():
    cfg = {'enabled': True, 'url': 'http://z:1', 'org': 'O', 'token_env': 'T'}
    assert si.from_config(cfg, {}) is None                                   # the token variable is not set
    assert si.from_config(cfg, {'T': ''}) is None                            # or is empty
    assert si.from_config(dict(cfg, enabled=False), {'T': 't'}) is None      # switched off
    w = si.from_config(cfg, {'T': 't'})
    assert (w.url, w.org, w.bucket, w.token) == ('http://z:1', 'O', 'satellite_context', 't')
    w = si.from_config(dict(cfg, bucket='other'), {'T': 't'})
    assert w.bucket == 'other'
    assert si.from_config({k: v for k, v in cfg.items() if k != 'token_env'}, {'INFLUX_TOKEN': 'x'}).token == 'x'


def test_escape_tag_escapes_backslash_comma_equals_and_space_and_turns_a_number_into_text():
    assert escape_tag('a\\b') == 'a\\\\b'
    assert escape_tag('a,b') == 'a\\,b'
    assert escape_tag('a=b') == 'a\\=b'
    assert escape_tag('a b') == 'a\\ b'
    assert escape_tag(5905558) == '5905558'


def test_an_arctic_sea_ice_point_carries_the_arctic_dataset_tag_and_an_antarctic_one_the_antarctic_tag():
    arctic = dict(SEA_ICE, source='Bremen AMSR2 3.125 km v5.4 (Arctic grid)', ship_latitude='78.5')
    _, tags, _, _ = parse(si.line_for_row('sea_ice', arctic, '202627VSATs'))
    assert tags == {'voyage': '202627VSATs', 'dataset': 'asi-AMSR2-n3125-v5.4'}
    _, tags, _, _ = parse(si.line_for_row('sea_ice', SEA_ICE, '202627VSATs'))
    assert tags['dataset'] == 'asi-AMSR2-s3125-v5.4'
    _, tags, _, _ = parse(si.line_for_row('sea_ice', {k: v for k, v in arctic.items() if k != 'source'}, '202627VSATs'))
    assert tags['dataset'] == 'asi-AMSR2-s3125-v5.4'                 # an old file without the column is Antarctic
