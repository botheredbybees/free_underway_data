"""The runner, ported from the satellite and Argo sidecar tests. Fakes only: no network."""
import datetime as dt

import pytest

from free_underway_data import registry
from free_underway_data.errors import NoPosition, ProductError
from free_underway_data.position import make_position_reader
from free_underway_data.registry import FILES, PRODUCTS
from free_underway_data.runner import run
from free_underway_data.sources.osmc import DRIFTER_COLUMNS, fetch_drifters
from free_underway_data.writer import day_file

LEGACY_CSV = {"source": "csv", "path": "{voyage_dir}/underwaymerger/uwy_data_1min_resolution.csv",
              "columns": {"time": "_time", "latitude": "latitude-[deg]", "longitude": "longitude-[deg]"},
              "time_format": "%Y-%m-%d %H:%M", "max_age_hours": 3.0}
POSITION = make_position_reader(LEGACY_CSV)
OUT_DIRNAME = "satellite_and_argo_data"

UTC = dt.timezone.utc
NOW = dt.datetime(2026, 11, 27, 19, 45, tzinfo=UTC)
POS = (dt.datetime(2026, 11, 27, 19, 18, tzinfo=UTC), -43.26912, 147.56167)


def write_position_csv(path, rows, header='_time,latitude_1-[x],latitude-[deg],longitude-[deg],other'):
    path.write_text(header + '\n' + '\n'.join(rows) + '\n')
    return path


class FakeResponse:
    def __init__(self, text):
        self.text = text
        self.content = text.encode()


class FakeNet:
    """Answers by the first matching fragment of the URL; records what was asked."""

    def __init__(self, answers):
        self.answers = answers
        self.urls = []
        self.bytes = 0

    def get(self, url):
        self.urls.append(url)
        for fragment, answer in self.answers:
            if fragment in url:
                if isinstance(answer, Exception):
                    raise answer
                return FakeResponse(answer)
        raise ProductError(f'unexpected URL {url}')


def make_voyage(tmp_path, voyage='202627VSATS'):
    vdir = tmp_path / voyage
    (vdir / 'underwaymerger').mkdir(parents=True)
    write_position_csv(vdir / 'underwaymerger' / 'uwy_data_1min_resolution.csv',
                       ['2026-11-27 19:18,1,-43.26912,147.56167,x'])
    return vdir


def fake_products(monkeypatch, ok=None, bad=None):
    table = {}
    for name in ok or []:
        table[name] = lambda now, pos, net, _n=name, **k: [(_n, ['run_time_utc', 'v'], {'run_time_utc': 'r', 'v': '1'})]

    def broken(now, pos, net, **k):
        raise ProductError('source down')

    def crashing(now, pos, net, **k):
        raise KeyError('bug')

    for name in bad or []:
        table[name] = broken
    table['crash'] = crashing
    monkeypatch.setattr(registry, 'PRODUCTS', table)


def test_run_writes_rows_readme_and_reports_each_product(tmp_path, monkeypatch):
    vdir = make_voyage(tmp_path)
    fake_products(monkeypatch, ok=['waves'], bad=['sea_ice'])
    state = {}
    res = run(NOW, '202627VSATS', str(tmp_path), ['waves', 'sea_ice', 'crash'], state, position=POSITION)
    assert res['waves'].startswith('ok') and 'source down' in res['sea_ice'] and 'KeyError' in res['crash']
    folder = vdir / OUT_DIRNAME
    assert (folder / 'copernicus_marine' / 'waves' / 'waves_2026-11-27.csv').read_text() == 'run_time_utc,v\nr,1\n'
    assert (folder / 'README.txt').exists() and not (folder / 'sea_ice').exists()
    assert state['status']['waves']['error'] is None and state['status']['sea_ice']['error'] == 'source down'
    assert state['status']['sea_ice']['last_run'] == '2026-11-27T19:45:00Z'


def test_run_keeps_the_last_success_time_when_a_later_run_fails(tmp_path, monkeypatch):
    make_voyage(tmp_path)
    fake_products(monkeypatch, ok=['waves'])
    state = {}
    run(NOW, '202627VSATS', str(tmp_path), ['waves'], state, position=POSITION)
    fake_products(monkeypatch, bad=['waves'])
    run(NOW + dt.timedelta(hours=2), '202627VSATS', str(tmp_path), ['waves'], state, position=POSITION)
    st = state['status']['waves']
    assert st['last_success'] == '2026-11-27T19:45:00Z' and st['last_run'] == '2026-11-27T21:45:00Z' and st['error']


def test_dry_run_writes_nothing(tmp_path, monkeypatch, capsys):
    vdir = make_voyage(tmp_path)
    fake_products(monkeypatch, ok=['waves'])
    run(NOW, '202627VSATS', str(tmp_path), ['waves'], {}, dry_run=True, position=POSITION)
    assert not (vdir / OUT_DIRNAME).exists()
    assert 'waves' in capsys.readouterr().out


def test_run_never_creates_the_voyage_folder(tmp_path, monkeypatch):
    fake_products(monkeypatch, ok=['waves'])
    with pytest.raises(NoPosition, match='not creating'):
        run(NOW, '202627VSATS', str(tmp_path), ['waves'], {}, position=POSITION)
    assert list(tmp_path.iterdir()) == []


def test_run_with_a_stale_position_writes_nothing(tmp_path, monkeypatch):
    vdir = make_voyage(tmp_path)
    fake_products(monkeypatch, ok=['waves'])
    with pytest.raises(NoPosition):
        run(NOW + dt.timedelta(hours=8), '202627VSATS', str(tmp_path), ['waves'], {}, position=POSITION)
    assert not (vdir / OUT_DIRNAME).exists()


def test_run_puts_a_float_note_in_the_status_line(tmp_path, monkeypatch):
    make_voyage(tmp_path)

    def noting(now, pos, net, state=None, **k):
        state.setdefault('notes', {})['argo'] = 'new Argo platform type not in the known list: X'
        return [('argo', ['run_time_utc'], {'run_time_utc': 'r'})]

    monkeypatch.setattr(registry, 'PRODUCTS', {'argo': noting})
    res = run(NOW, '202627VSATS', str(tmp_path), ['argo'], {}, position=POSITION)
    assert res['argo'] == 'ok: 1 row(s) [new Argo platform type not in the known list: X]'


def test_run_records_how_long_each_product_took(tmp_path, monkeypatch):
    make_voyage(tmp_path)
    fake_products(monkeypatch, ok=['waves'], bad=['sea_ice'])
    state = {}
    run(NOW, '202627VSATS', str(tmp_path), ['waves', 'sea_ice'], state, position=POSITION)
    assert isinstance(state['status']['waves']['seconds'], float) and isinstance(state['status']['sea_ice']['seconds'], float)


def test_a_new_voyage_lists_the_floats_in_range_afresh(tmp_path, monkeypatch):
    make_voyage(tmp_path, '202627VSATS')
    make_voyage(tmp_path, '202627020')
    fake_products(monkeypatch, ok=['waves'])
    state = {'voyage': '202627VSATS', 'argo_seen': ['5905558:104'], 'argo_bgc_seen': ['5907054:96']}
    run(NOW, '202627VSATS', str(tmp_path), ['waves'], state, position=POSITION)
    assert state['argo_seen'] == ['5905558:104']                                 # same voyage: kept
    run(NOW, '202627020', str(tmp_path), ['waves'], state, position=POSITION)
    assert state['argo_seen'] == [] and state['argo_bgc_seen'] == [] and state['voyage'] == '202627020'


def test_many_rows_of_one_family_are_written_in_one_go(tmp_path, monkeypatch):
    vdir = make_voyage(tmp_path)
    cols = ['platform_number', 'pres_dbar']

    def levels(now, pos, net, **k):
        return [('argo_levels', cols, {'platform_number': '1', 'pres_dbar': str(i)}) for i in range(500)]

    monkeypatch.setattr(registry, 'PRODUCTS', {'argo': levels})
    opened = []
    real_open = open

    def counting_open(path, *a, **k):
        if str(path).endswith('.csv') and 'satellite_and_argo_data' in str(path):
            opened.append(path)
        return real_open(path, *a, **k)

    monkeypatch.setattr('builtins.open', counting_open)
    run(NOW, '202627VSATS', str(tmp_path), ['argo'], {}, position=POSITION)
    monkeypatch.undo()
    lines = (vdir / OUT_DIRNAME / 'argo' / 'argo_profile_levels_nearby_2026-11-27.csv').read_text().splitlines()
    assert len(lines) == 501 and lines[0] == 'platform_number,pres_dbar' and len(opened) == 1


def test_dry_run_shows_only_a_few_rows_of_a_long_family(tmp_path, monkeypatch, capsys):
    make_voyage(tmp_path)

    def levels(now, pos, net, **k):
        return [('argo_levels', ['v'], {'v': str(i)}) for i in range(10)]

    monkeypatch.setattr(registry, 'PRODUCTS', {'argo': levels})
    run(NOW, '202627VSATS', str(tmp_path), ['argo'], {}, dry_run=True, position=POSITION)
    out = capsys.readouterr().out
    assert out.count('argo_levels {') == 3 and 'argo_levels: ... 7 more row(s)' in out


OSMC_HEAD = ('platform_code,platform_type,country,time,latitude,longitude,observation_depth,sst,slp\n'
             ',,,UTC,degrees_north,degrees_east,,Deg C,hPa\n')


OSMC_BOX = OSMC_HEAD + (
    '4804064,DRIFTING BUOYS,UNITED STATES,2026-11-27T17:00:00Z,-44.00,148.30,0.0,15.33,1023.0\n'
    '4804064,DRIFTING BUOYS,UNITED STATES,2026-11-27T18:00:00Z,-44.01,148.31,0.0,15.30,NaN\n'
    '7810060,DRIFTING BUOYS,UNKNOWN,2026-11-27T18:00:00Z,-47.40,150.00,0.0,9.10,1011.0\n'
    '6801826,DRIFTING BUOYS,UNITED STATES,2026-11-27T18:00:00Z,-49.50,154.00,0.0,8.0,1000.0\n'
    ',DRIFTING BUOYS,UNKNOWN,2026-11-27T18:00:00Z,-44.0,148.0,0.0,15.0,1000.0\n'
    '4804064,DRIFTING BUOYS,UNITED STATES,not-a-time,-44.0,148.0,0.0,15.0,1000.0\n')


OSMC_TRACK_4804064 = ('platform_code,time,latitude,longitude\n,UTC,degrees_north,degrees_east\n'
                      '4804064,2026-11-27T16:00:00Z,-43.99,148.29\n4804064,2026-11-27T17:00:00Z,-44.00,148.30\n'
                      '4804064,2026-11-27T18:00:00Z,-44.01,148.31\n')


OSMC_TRACK_7810060 = ('platform_code,time,latitude,longitude\n,UTC,degrees_north,degrees_east\n'
                      '7810060,2026-11-27T17:00:00Z,-47.39,149.99\n7810060,2026-11-27T18:00:00Z,-47.40,150.00\n')


DRIFT_NOW = dt.datetime(2026, 11, 27, 20, 25, tzinfo=UTC)


def drifter_net(box=OSMC_BOX, tracks=None):
    tracks = tracks or {'4804064': OSMC_TRACK_4804064, '7810060': OSMC_TRACK_7810060}
    answers = [(f'platform_code=%22{code}%22', text) for code, text in tracks.items()]
    return FakeNet(answers + [('latitude%3E=', box)])


def test_drifter_files_and_state_follow_the_other_products(tmp_path, monkeypatch):
    assert 'drifters' in PRODUCTS and 'drifters' in FILES
    assert day_file('/f', 'drifters', NOW) == '/f/noaa_osmc/drifters/drifters_nearby_2026-11-27.csv'
    make_voyage(tmp_path, '202627VSATS')
    make_voyage(tmp_path, '202627020')
    fake_products(monkeypatch, ok=['waves'])
    state = {'voyage': '202627VSATS', 'drifter_seen': ['4804064:2026-11-27T17:00:00Z']}
    run(NOW, '202627VSATS', str(tmp_path), ['waves'], state, position=POSITION)
    assert state['drifter_seen'] == ['4804064:2026-11-27T17:00:00Z']
    run(NOW, '202627020', str(tmp_path), ['waves'], state, position=POSITION)
    assert state['drifter_seen'] == []


def test_a_run_writes_drifter_rows_to_their_own_folder_and_the_note_reaches_the_status_line(tmp_path, monkeypatch):
    vdir = make_voyage(tmp_path, '202627VSATS')
    monkeypatch.setattr(registry, 'PRODUCTS', {'drifters': lambda now, pos, net, state=None, **k: fetch_drifters(now, pos, net, state=state)})
    net = drifter_net()
    res = run(DRIFT_NOW, '202627VSATS', str(tmp_path), ['drifters'], {}, net=net, position=POSITION)
    assert res['drifters'] == 'ok: 3 row(s)'
    text = (vdir / OUT_DIRNAME / 'noaa_osmc' / 'drifters' / 'drifters_nearby_2026-11-27.csv').read_text().splitlines()
    assert text[0] == ','.join(DRIFTER_COLUMNS) and len(text) == 4 and text[1].split(',')[4] == '4804064'
    assert 'noaa_osmc/drifters/drifters_nearby' in registry.readme_text(['drifters'], False)
