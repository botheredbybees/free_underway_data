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
from free_underway_data.sources.argo import ARGO_COLUMNS, ARGO_LEVEL_COLUMNS, fetch_argo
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
    m, tags, fields, ns = parse(si.line_for_row('sea_ice', SEA_ICE, 'VOYAGE01'))
    assert m == 'sea_ice' and ns == SHIP_NS
    assert tags == {'voyage': 'VOYAGE01', 'dataset': 'asi-AMSR2-s3125-v5.4'}
    assert fields['ice_edge_distance_km'] == '2249.9' and fields['ship_latitude'] == '-42.88302'
    assert fields['product_valid_date'] == '"2026-11-26"' and fields['product_age_days'] == '1.98'
    assert 'sea_ice_concentration_pct' not in fields          # empty in the CSV: left out, not written as 0


def test_a_position_product_with_no_value_at_the_ship_is_not_stored():
    row = {'ship_time_utc': '2026-11-27T23:20:00Z', 'ship_latitude': '-42.88', 'ship_longitude': '147.34',
           'product_valid_time_utc': '2026-11-27T21:00:00Z', 'product_age_days': '0.1', 'sig_wave_height_m': '',
           'mean_wave_direction_from_deg': ''}
    assert si.line_for_row('waves', row, 'VOYAGE01') is None
    row['sig_wave_height_m'] = '1.2'
    assert 'sig_wave_height_m=1.2' in si.line_for_row('waves', row, 'VOYAGE01')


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
    m, tags, fields, ns = parse(si.line_for_row('argo', ARGO, 'VOYAGE01'))
    assert m == 'argo_profiles' and ns == PROFILE_NS
    assert tags == {'voyage': 'VOYAGE01', 'dataset': 'ArgoFloats', 'platform_number': '5905558', 'platform_type': 'ARVOR',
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
    n = si.Influx('http://x:8086/', 'MYORG', 'satellite_context', 'SECRET', post).write(['a', 'b', 'c'])
    assert n == 3 and len(post.calls) == 2
    url, params, headers, data = post.calls[0]
    assert url == 'http://x:8086/api/v2/write' and params == {'org': 'MYORG', 'bucket': 'satellite_context', 'precision': 'ns'}
    assert data == b'a\nb\n' and post.calls[1][3] == b'c\n'


def test_write_errors_never_contain_the_token():
    for post in (FakePost(status=404, text='bucket not found'), FakePost(exc=requests.ConnectionError('SECRET refused'))):
        with pytest.raises(si.InfluxError) as e:
            si.Influx('http://x:8086', 'MYORG', 'b', 'SECRET', post).write(['a'])
        assert 'SECRET' not in str(e.value)
    with pytest.raises(si.InfluxError, match='404'):
        si.Influx('http://x:8086', 'MYORG', 'b', 'SECRET', FakePost(status=404, text='bucket not found')).write(['a'])


def make_voyage(tmp_path, voyage='VOYAGE01'):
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
    res = run(NOW, 'VOYAGE01', str(tmp_path), ['waves'], {}, influx=influx, position=POSITION)
    assert res['waves'].startswith('ok') and res['influx'] == 'ok: 1 point(s)'
    assert parse(influx.lines[0])[0] == 'waves' and 'sig_wave_height_m=1.2' in influx.lines[0]
    assert (vdir / OUT_DIRNAME / 'copernicus_marine' / 'waves').exists()


def test_an_influx_failure_is_reported_and_keeps_the_csv_rows(tmp_path, monkeypatch):
    vdir = make_voyage(tmp_path)
    monkeypatch.setattr(registry, 'PRODUCTS', {'waves': waves_product})
    state = {}
    res = run(NOW, 'VOYAGE01', str(tmp_path), ['waves'], state, influx=FakeInflux(fail='bucket gone'), position=POSITION)
    assert res['waves'].startswith('ok') and res['influx'] == 'error: bucket gone'
    assert state['status']['influx']['error'] == 'bucket gone'
    assert list((vdir / OUT_DIRNAME / 'copernicus_marine' / 'waves').glob('*.csv'))


def test_dry_run_counts_the_points_and_writes_none(tmp_path, monkeypatch):
    make_voyage(tmp_path)
    monkeypatch.setattr(registry, 'PRODUCTS', {'waves': waves_product})
    influx = FakeInflux()
    res = run(NOW, 'VOYAGE01', str(tmp_path), ['waves'], {}, dry_run=True, influx=influx, position=POSITION)
    assert res['influx'] == '1 point(s) would be written' and influx.lines == []


def test_without_a_writer_nothing_changes(tmp_path, monkeypatch):
    make_voyage(tmp_path)
    monkeypatch.setattr(registry, 'PRODUCTS', {'waves': waves_product})
    assert 'influx' not in run(NOW, 'VOYAGE01', str(tmp_path), ['waves'], {}, position=POSITION)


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
    m, tags, fields, ns = parse(si.line_for_row('drifters', DRIFTER, 'VOYAGE01'))
    assert m == 'drifters' and ns == int(dt.datetime(2026, 11, 27, 18, 0, tzinfo=UTC).timestamp()) * 1_000_000_000
    assert tags == {'voyage': 'VOYAGE01', 'dataset': 'OSMC_flattened', 'platform_code': '4804064'}
    assert fields['sst_degC'] == '15.3' and fields['latitude'] == '-44.01' and fields['distance_km'] == '90.5'
    assert fields['country'] == '"UNITED STATES"' and 'slp_hPa' not in fields


def test_drifters_are_in_the_backfill(tmp_path):
    vdir = make_voyage(tmp_path)
    folder = str(vdir / OUT_DIRNAME)
    append_rows(day_file(folder, 'drifters', NOW), DRIFTER_COLUMNS, [DRIFTER])
    lines = si.backfill_lines(folder, 'VOYAGE01', FILES)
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
    _, tags, _, _ = parse(si.line_for_row('sea_ice', arctic, 'VOYAGE01'))
    assert tags == {'voyage': 'VOYAGE01', 'dataset': 'asi-AMSR2-n3125-v5.4'}
    _, tags, _, _ = parse(si.line_for_row('sea_ice', SEA_ICE, 'VOYAGE01'))
    assert tags['dataset'] == 'asi-AMSR2-s3125-v5.4'
    _, tags, _, _ = parse(si.line_for_row('sea_ice', {k: v for k, v in arctic.items() if k != 'source'}, 'VOYAGE01'))
    assert tags['dataset'] == 'asi-AMSR2-s3125-v5.4'                 # an old file without the column is Antarctic


# --- Adjusted Argo values in the profile point -----------------------------------------------------------------------

ADJ_LIST = ('platform_number,cycle_number,time,latitude,longitude,platform_type,wmo_inst_type,data_mode\n'
            ',,UTC,degrees_north,degrees_east,,,\n'
            '5905558,104,2026-11-26T13:37:20Z,-43.5,147.5,APEX,846,A\n'
            '1902027,368,2026-11-26T15:29:53Z,-43.4,147.4,ARVOR,844,R\n'
            '7777777,5,2026-11-26T01:00:00Z,-43.6,147.6,SOLO_II,853,A\n')
LEVEL_HEAD = ('pres,temp,temp_qc,psal,psal_qc,temp_adjusted,temp_adjusted_qc,psal_adjusted,psal_adjusted_qc,pres_adjusted,'
              'pres_adjusted_qc,data_mode\ndecibar,degree_C,,PSU,,degree_C,,PSU,,decibar,,\n')
LEVELS_BY_PLATFORM = {
    '5905558': LEVEL_HEAD + '0.3,15.718,1,34.968,1,15.7184,1,34.9686,2,0.3,1,A\n1.5,15.5,1,34.97,1,15.4,1,34.9,1,1.5,1,A\n',
    '1902027': LEVEL_HEAD + '0.5,9.1,1,34.1,1,NaN,,NaN,,NaN,,R\n',                                    # real time: no adjusted
    '7777777': LEVEL_HEAD + '0.2,,,,,12.5,1,34.2,1,0.2,1,A\n3.0,11.1,1,34.2,1,11.0,1,34.0,1,3.0,1,A\n20.0,8,1,34,1,8,1,34,1,20,1,A\n',
}


class AdjResponse:
    def __init__(self, text):
        self.text = text
        self.content = text.encode()


class AdjNet:
    def get(self, url):
        if 'distinct' in url:
            return AdjResponse(ADJ_LIST)
        for platform, text in LEVELS_BY_PLATFORM.items():
            if f'%22{platform}%22' in url or f'"{platform}"' in url:
                return AdjResponse(text)
        raise AssertionError('unexpected ' + url)


ADJ_NOW = dt.datetime(2026, 11, 27, 19, 45, tzinfo=UTC)


def live_argo_rows():
    return fetch_argo(ADJ_NOW, (dt.datetime(2026, 11, 27, 19, 18, tzinfo=UTC), -43.27, 147.56), AdjNet(), state={})


def write_argo_day(tmp_path, with_levels=True, skip_levels_of=()):
    folder = str(make_voyage(tmp_path) / OUT_DIRNAME)
    rows = live_argo_rows()
    for sub, cols, row in rows:
        if sub == 'argo_levels' and (not with_levels or row['platform_number'] in skip_levels_of):
            continue
        append_rows(day_file(folder, sub, ADJ_NOW), cols, [row])
    return folder, rows


def argo_profile_lines(lines):
    return {parse(l)[1]['platform_number']: l for l in lines if l.startswith('argo_profiles,')}


def test_argo_line_has_the_adjusted_fields_only_when_the_row_has_them():
    row = dict(ARGO, temp_adjusted_degC='15.718', psal_adjusted_psu='34.969', temp_adjusted_qc='1', psal_adjusted_qc='2')
    _, _, fields, _ = parse(si.line_for_row('argo', row, 'V'))
    assert fields['temp_adjusted_degC'] == '15.718' and fields['psal_adjusted_psu'] == '34.969'
    assert fields['temp_adjusted_qc'] == '"1"' and fields['psal_adjusted_qc'] == '"2"'
    for blank in ('', None):
        row = dict(ARGO, temp_adjusted_degC=blank, psal_adjusted_psu=blank, temp_adjusted_qc=blank, psal_adjusted_qc=blank)
        _, _, fields, _ = parse(si.line_for_row('argo', row, 'V'))
        assert not [k for k in fields if 'adjusted' in k]
    _, _, fields, _ = parse(si.line_for_row('argo', ARGO, 'V'))
    assert not [k for k in fields if 'adjusted' in k]


def test_backfilled_profile_lines_equal_the_live_lines_for_every_profile(tmp_path):
    folder, rows = write_argo_day(tmp_path)
    live = argo_profile_lines(si.line_for_row(s, r, 'V') for s, _, r in rows if s == 'argo')
    back = argo_profile_lines(si.backfill_lines(folder, 'V', FILES))
    assert set(live) == set(back) == {'5905558', '1902027', '7777777'}
    assert back == live
    assert parse(live['5905558'])[2]['temp_adjusted_degC'] == '15.718'
    assert parse(live['5905558'])[2]['psal_adjusted_qc'] == '"2"'


def test_backfill_realtime_profile_has_no_adjusted_fields_and_no_error(tmp_path):
    folder, _ = write_argo_day(tmp_path)
    line = argo_profile_lines(si.backfill_lines(folder, 'V', FILES))['1902027']
    assert not [k for k in parse(line)[2] if 'adjusted' in k]


def test_backfill_uses_the_shallowest_level_with_a_raw_temperature_like_the_live_path(tmp_path):
    folder, _ = write_argo_day(tmp_path)
    fields = parse(argo_profile_lines(si.backfill_lines(folder, 'V', FILES))['7777777'])[2]
    assert fields['pres_dbar'] == '3.0' and fields['temp_adjusted_degC'] == '11.0' and fields['psal_adjusted_psu'] == '34.0'   # not the 0.2 dbar row


def test_backfill_without_a_levels_file_or_levels_rows_gives_plain_profile_lines(tmp_path):
    folder, _ = write_argo_day(tmp_path, skip_levels_of=('5905558',))
    lines = argo_profile_lines(si.backfill_lines(folder, 'V', FILES))
    assert len(lines) == 3 and not [k for k in parse(lines['5905558'])[2] if 'adjusted' in k]
    other = tmp_path / 'other'
    other.mkdir()
    folder2, _ = write_argo_day(other, with_levels=False)
    assert not any('adjusted' in l for l in argo_profile_lines(si.backfill_lines(folder2, 'V', FILES)).values())


def test_backfill_leaves_the_level_lines_alone_and_ignores_a_profile_deeper_than_15_dbar(tmp_path):
    folder, rows = write_argo_day(tmp_path)
    level_lines = [l for l in si.backfill_lines(folder, 'V', FILES) if l.startswith('argo_levels,')]
    assert level_lines == [x for x in (si.line_for_row(s, r, 'V') for s, _, r in rows if s == 'argo_levels') if x]
    deep = str(tmp_path / 'deep')
    append_rows(day_file(deep, 'argo', ADJ_NOW), ARGO_COLUMNS, [ARGO])
    append_rows(day_file(deep, 'argo_levels', ADJ_NOW), ARGO_LEVEL_COLUMNS, [
        {'platform_number': '5905558', 'cycle_number': '104', 'profile_time_utc': '2026-11-26T13:37:20Z', 'pres_dbar': '40',
         'temp_degC': '12', 'temp_adjusted_degC': '12.1', 'temp_adjusted_qc': '1'}])
    [line] = [l for l in si.backfill_lines(deep, 'V', FILES) if l.startswith('argo_profiles,')]
    assert not [k for k in parse(line)[2] if 'adjusted' in k]


def test_backfill_still_counts_a_malformed_row_once(tmp_path):
    folder, _ = write_argo_day(tmp_path)
    with open(day_file(folder, 'argo_levels', ADJ_NOW), 'a') as f:
        f.write('5905558,104,2026-11-26T13:37:20Z,A,5.0\n')            # cut off
    lines = si.backfill_lines(folder, 'V', FILES)
    assert lines.malformed == 1


# --- Argo BGC adjusted values in the profile point (live only) ----------------------------------------------------------

def bgc_live_rows(levels):
    import test_argo as ta
    from free_underway_data.sources.argo import fetch_argo_bgc
    net = ta.FakeNet([('distinct', ta.BGC_LIST), ('orderBy', levels)])
    return fetch_argo_bgc(ADJ_NOW, (dt.datetime(2026, 11, 27, 19, 18, tzinfo=UTC), -43.27, 147.56), net, state={})


def test_bgc_profile_line_has_the_adjusted_fields_from_the_row_and_none_when_blank():
    import test_argo as ta
    rows = bgc_live_rows(ta.BGC_ADJ_LEVELS)
    [line] = [si.line_for_row(s, r, 'V') for s, _, r in rows if s == 'argo_bgc']
    m, _, fields, _ = parse(line)
    assert m == 'argo_bgc_profiles'
    assert fields['doxy_adjusted_umol_kg'] == '276.12' and fields['doxy_adjusted_qc'] == '"1"'
    assert fields['nitrate_adjusted_umol_kg'] == '11.5' and fields['nitrate_adjusted_qc'] == '"2"'
    assert fields['chla_adjusted_mg_m3'] == '0.5' and fields['bbp700_adjusted_per_m'] == '0.0017'
    assert fields['downwelling_par_adjusted_umol_quanta_m2_s'] == '0.55' and fields['par_adjusted_qc'] == '"1"'
    assert fields['temp_adjusted_degC'] == '8.6' and fields['psal_adjusted_psu'] == '34.32'
    assert fields['temp_adjusted_qc'] == '"1"' and fields['psal_adjusted_qc'] == '"2"'
    assert fields['doxy_umol_kg'] == '275.09' and fields['doxy_qc'] == '"3"'
    assert 'ph_adjusted_total' not in fields and 'ph_adjusted_qc' not in fields          # absent, not 0 and not ""
    rt = bgc_live_rows(ta.BGC_REALTIME_LEVELS)
    [line] = [si.line_for_row(s, r, 'V') for s, _, r in rt if s == 'argo_bgc']
    assert not [k for k in parse(line)[2] if 'adjusted' in k]
    assert 'doxy_umol_kg' in parse(line)[2]


def test_bgc_levels_lines_do_not_carry_adjusted_fields():
    import test_argo as ta
    rows = bgc_live_rows(ta.BGC_ADJ_LEVELS)
    lines = [si.line_for_row(s, r, 'V') for s, _, r in rows if s == 'argo_bgc_levels']
    assert len(lines) == 3
    for line in lines:
        assert not [k for k in parse(line)[2] if 'adjusted' in k]


def test_bgc_backfill_from_csv_gives_plain_profile_lines_without_error(tmp_path):
    """The BGC levels CSV does not hold the adjusted values (a header change mid-day would corrupt a day file), so a backfilled
    BGC profile line has the raw fields only. InfluxDB merges the fields of a point with the same series and time, so a backfill
    does not remove adjusted fields the live run wrote."""
    import test_argo as ta
    folder = str(make_voyage(tmp_path) / OUT_DIRNAME)
    rows = bgc_live_rows(ta.BGC_ADJ_LEVELS)
    for sub, cols, row in rows:
        append_rows(day_file(folder, sub, ADJ_NOW), cols, [row])
    back = [line for line in si.backfill_lines(folder, 'V', FILES) if line.startswith('argo_bgc_profiles,')]
    live = [si.line_for_row(s, r, 'V') for s, _, r in rows if s == 'argo_bgc']
    assert len(back) == 1 and not [k for k in parse(back[0])[2] if 'adjusted' in k]
    live_raw = {k: v for k, v in parse(live[0])[2].items() if 'adjusted' not in k}
    assert parse(back[0])[2] == live_raw and parse(back[0])[1] == parse(live[0])[1] and parse(back[0])[3] == parse(live[0])[3]
    back_levels = [line for line in si.backfill_lines(folder, 'V', FILES) if line.startswith('argo_bgc_levels,')]
    assert back_levels == [x for x in (si.line_for_row(s, r, 'V') for s, _, r in rows if s == 'argo_bgc_levels') if x]
