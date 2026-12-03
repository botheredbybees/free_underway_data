"""`history --valid-on-day`: each daily product takes the field valid on the sample's own UTC day; a missing day gives an empty row."""
import datetime as dt
import os

import numpy as np
import pytest

from free_underway_data import cli, history, registry, runner
from free_underway_data.errors import ProductError
from free_underway_data.sources import bremen, coastwatch, copernicus

from test_bremen import TifNet
from test_coastwatch import FakeNet
from test_copernicus import fake_dataset
from test_history import args, history_setup

UTC = dt.timezone.utc
NOW = dt.datetime(2026, 11, 20, 12, 0, tzinfo=UTC)          # a sample at noon on 20 November
POS = (dt.datetime(2026, 11, 20, 11, 30, tzinfo=UTC), -60.0, 140.0)

MUR = ('time,latitude,longitude,analysed_sst,sea_ice_fraction\nUTC,degrees_north,degrees_east,degree_C,1\n'
       '{t},-60.0,140.0,1.5,0.2\n')
VIIRS = ('time,altitude,latitude,longitude,chlor_a\nUTC,m,degrees_north,degrees_east,mg m-3\n{t},0.0,-60.0,140.0,0.4\n')


# --- the daily products ---------------------------------------------------------------------------------------------------

def test_mur_asks_for_the_sample_day_only_and_keeps_its_field():
    net = FakeNet([('jplMURSST41', MUR.format(t='2026-11-20T09:00:00Z'))])
    [(_, _, row)] = coastwatch.fetch_sst(NOW, POS, net, as_of=24, valid_on_day=True)
    assert '(2026-11-20T00:00:00Z):(2026-11-20T23:59:59Z)' in net.urls[0].replace('%3A', ':')
    assert row['sst_degC'] == '1.5' and row['product_valid_time_utc'] == '2026-11-20T09:00:00Z' and row['product_age_days'] == '0.12'


def test_mur_with_only_another_day_answered_is_an_empty_row_and_a_note_not_the_other_day():
    state = {}
    net = FakeNet([('jplMURSST41', MUR.format(t='2026-11-21T09:00:00Z'))])           # ERDDAP moved the range to the next day it has
    [(sub, cols, row)] = coastwatch.fetch_sst(NOW, POS, net, as_of=24, valid_on_day=True, state=state)
    assert sub == 'sst_mur' and cols == coastwatch.SST_COLUMNS
    assert row['sst_degC'] == '' and row['product_valid_time_utc'] == '' and row['ship_latitude'] == '-60'
    assert row['source'].startswith('NOAA CoastWatch ERDDAP jplMURSST41')
    assert state['notes']['sst_mur'] == 'valid-on-day: no field valid on 2026-11-20, row left empty'


def test_mur_404_is_a_day_without_a_field_but_a_dead_server_is_still_an_error():
    state = {}
    [(_, _, row)] = coastwatch.fetch_sst(NOW, POS, FakeNet([('jplMURSST41', ProductError('HTTP 404 from x: no matching rows'))]),
                                         valid_on_day=True, state=state)
    assert row['sst_degC'] == '' and 'sst_mur' in state['notes']
    with pytest.raises(ProductError, match='HTTP 403'):
        coastwatch.fetch_sst(NOW, POS, FakeNet([('jplMURSST41', ProductError('coastwatch.pfeg.noaa.gov: HTTP 403'))]), valid_on_day=True)
    with pytest.raises(ProductError, match='ReadTimeout'):
        coastwatch.fetch_sst(NOW, POS, FakeNet([('jplMURSST41', ProductError('x: ReadTimeout'))]), valid_on_day=True)


def test_viirs_takes_the_day_and_an_empty_day_gives_an_empty_row():
    net = FakeNet([('noaacwN20VIIRSchlaDaily', VIIRS.format(t='2026-11-20T12:00:00Z'))])
    [(_, _, row)] = coastwatch.fetch_ocean_colour(NOW, POS, net, valid_on_day=True)
    assert row['chlor_a_mg_m3'] == '0.4' and row['product_valid_time_utc'] == '2026-11-20T12:00:00Z'
    state = {}
    net = FakeNet([('noaacwN20VIIRSchlaDaily', VIIRS.format(t='2026-11-19T12:00:00Z'))])
    [(_, _, row)] = coastwatch.fetch_ocean_colour(NOW, POS, net, valid_on_day=True, state=state)
    assert row['chlor_a_mg_m3'] == '' and 'chlorophyll_noaa20' in state['notes']


def test_without_the_flag_the_coastwatch_calls_are_what_they_were():
    net = FakeNet([('jplMURSST41', MUR.format(t='2026-11-19T09:00:00Z'))])
    [(_, _, row)] = coastwatch.fetch_sst(NOW, POS, net, as_of=24)
    assert row['product_valid_time_utc'] == '2026-11-19T09:00:00Z'
    assert coastwatch._time_selector(NOW, False, 5) == '(last)'


def asked(calls, times):
    def open_fn(dataset, variables, lat, lon, end, **kw):
        calls.append((dataset, end, kw))
        return fake_dataset({v: [1.0] * len(times) for v in variables}, units={'analysed_sst': 'degree_C'}, times=times)
    return open_fn


@pytest.mark.parametrize('fetch, name', [(copernicus.fetch_sst_ostia, 'sst_ostia'),
                                         (copernicus.fetch_chlorophyll_copernicus, 'chlorophyll_copernicus'),
                                         (copernicus.fetch_currents_sea_level, 'currents_sea_level')])
def test_copernicus_daily_products_ask_for_the_day_and_use_a_field_stamped_on_it(fetch, name):
    calls = []
    [(sub, _, row)] = fetch(NOW, POS, None, open_fn=asked(calls, ('2026-11-20',)), as_of=24, valid_on_day=True)
    assert sub == name and row['product_valid_time_utc'] == '2026-11-20T00:00:00Z'
    assert calls[0][1] == dt.datetime(2026, 11, 20, 23, 59, 59, tzinfo=UTC) and calls[0][2] == {'hours': 24}


@pytest.mark.parametrize('fetch, name', [(copernicus.fetch_sst_ostia, 'sst_ostia'),
                                         (copernicus.fetch_chlorophyll_copernicus, 'chlorophyll_copernicus'),
                                         (copernicus.fetch_currents_sea_level, 'currents_sea_level')])
def test_copernicus_day_with_no_step_or_a_step_of_another_day_is_an_empty_row(fetch, name):
    for times in ((), ('2026-11-19',), ('2026-11-21',)):
        state = {}
        ds = lambda *a, **k: fake_dataset({v: [1.0] * len(times) for v in ('adt', 'sla', 'ugos', 'vgos', 'CHL', 'analysed_sst', 'sea_ice_fraction')},
                                          units={'analysed_sst': 'degree_C'}, times=times)
        [(sub, _, row)] = fetch(NOW, POS, None, open_fn=ds, valid_on_day=True, state=state)
        assert sub == name and row['product_valid_time_utc'] == '' and row['product_age_days'] == ''
        assert state['notes'][name] == 'valid-on-day: no field valid on 2026-11-20, row left empty'


def test_copernicus_day_found_but_with_no_value_is_an_ordinary_row_with_empty_values():
    ds = lambda *a, **k: fake_dataset({'CHL': [np.nan]}, times=('2026-11-20',))
    state = {}
    [(_, _, row)] = copernicus.fetch_chlorophyll_copernicus(NOW, POS, None, open_fn=ds, valid_on_day=True, state=state)
    assert row['chlor_a_mg_m3'] == '' and row['product_valid_time_utc'] == '2026-11-20T00:00:00Z' and state == {}


def test_a_copernicus_error_other_than_no_time_steps_is_not_hidden():
    def broken(*a, **k):
        raise ProductError('login failed')
    with pytest.raises(ProductError, match='login failed'):
        copernicus.fetch_sst_ostia(NOW, POS, None, open_fn=broken, valid_on_day=True)


def test_without_the_flag_the_copernicus_calls_are_what_they_were():
    calls = []
    copernicus.fetch_sst_ostia(NOW, POS, None, open_fn=asked(calls, ('2026-11-19',)), as_of=24)
    assert calls[0][1] == NOW - dt.timedelta(days=1) and calls[0][2] == {}


# --- Bremen -----------------------------------------------------------------------------------------------------------------

def test_bremen_asks_for_the_sample_day_itself_not_yesterday(tmp_path):
    net = TifNet(b'II*\x00rest')
    path, day = bremen.find_bremen_file(NOW, net, str(tmp_path), on_day=True)
    assert day == dt.date(2026, 11, 20) and len(net.urls) == 1 and '20261120' in net.urls[0]
    assert bremen.find_bremen_file(NOW, TifNet(b'II*\x00rest'), str(tmp_path / 'b'))[1] == dt.date(2026, 11, 19)      # as before


def test_bremen_missing_map_for_the_day_is_no_day_field_and_does_not_step_back(tmp_path):
    class Net:
        urls = []

        def get(self, url):
            self.urls.append(url)
            raise ProductError('HTTP 404 from x: not found')
    net = Net()
    with pytest.raises(bremen.NoDayField):
        bremen.find_bremen_file(NOW, net, str(tmp_path), on_day=True)
    assert len(net.urls) == 1


def test_bremen_dead_server_or_a_web_page_is_an_error_not_a_missing_day(tmp_path):
    class Dead:
        def get(self, url):
            raise ProductError('host: ConnectTimeout')
    with pytest.raises(ProductError) as e:
        bremen.find_bremen_file(NOW, Dead(), str(tmp_path), on_day=True)
    assert not isinstance(e.value, bremen.NoDayField)
    with pytest.raises(ProductError, match='not a TIFF') as e:
        bremen.find_bremen_file(NOW, TifNet(b'<html>login</html>'), str(tmp_path), on_day=True)
    assert not isinstance(e.value, bremen.NoDayField) and os.listdir(tmp_path) == []


def test_bremen_fetch_gives_an_empty_row_for_a_missing_day(tmp_path):
    class Net:
        def get(self, url):
            raise ProductError('HTTP 404 from x')
    state = {}
    [(sub, cols, row)] = bremen.fetch_sea_ice(NOW, POS, Net(), cache_dir=str(tmp_path), valid_on_day=True, state=state)
    assert sub == 'sea_ice' and row['sea_ice_concentration_pct'] == '' and row['product_valid_date'] == ''
    assert row['source'].startswith('Bremen AMSR2') and state['notes']['sea_ice'].startswith('valid-on-day')


# --- the runner and the command ---------------------------------------------------------------------------------------------

def fake_table(monkeypatch, calls, missing_days=()):
    def make(name):
        def product(now, pos, net, state=None, **k):
            calls.append((name, now, k.get('valid_on_day'), k.get('as_of')))
            gap = k.get('valid_on_day') and now.strftime('%Y-%m-%d') in missing_days
            if gap:
                state.setdefault('notes', {})[name] = f'valid-on-day: no field valid on {now:%Y-%m-%d}, row left empty'
            return [(name, ['run_time_utc', 'ship_time_utc', 'v', 'source'],
                     {'run_time_utc': now.strftime('%Y-%m-%dT%H:%M:%SZ'), 'ship_time_utc': pos[0].strftime('%Y-%m-%dT%H:%M:%SZ'),
                      'v': '' if gap else '1', 'source': f'fake {name}'})]
        return product
    monkeypatch.setattr(registry, 'PRODUCTS', {n: make(n) for n in ('sea_ice', 'waves')})


def test_the_daily_products_are_the_six_with_one_field_a_day():
    assert registry.DAILY_PRODUCTS == ('sea_ice', 'sst_mur', 'chlorophyll_noaa20', 'sst_ostia', 'chlorophyll_copernicus', 'currents_sea_level')
    assert set(registry.DAILY_PRODUCTS) <= set(registry.PRODUCTS)


def test_only_the_daily_products_get_the_flag_and_the_day_suffix(tmp_path, monkeypatch, capsys):
    calls = []
    fake_table(monkeypatch, calls)
    cfg, tracks, out = history_setup(tmp_path)
    assert cli.main(args(cfg, tracks, out, '--valid-on-day')) == 0
    assert {(c[0], c[2]) for c in calls} == {('sea_ice', True), ('waves', None)}
    ice = open(os.path.join(out, 'VOY01/satellite_and_argo_data/bremen_amsr2/sea_ice/sea_ice_2026-01-11.csv')).read()
    waves = open(os.path.join(out, 'VOY01/satellite_and_argo_data/copernicus_marine/waves/waves_2026-01-11.csv')).read()
    assert 'fake sea_ice [backfilled, valid-on-day]' in ice and 'fake waves [backfilled]\n' in waves
    marker = open(os.path.join(out, 'VOY01/satellite_and_argo_data/BACKFILLED.txt')).read()
    assert '--valid-on-day' in marker and 'no other day is used' in marker


def test_without_the_flag_nothing_changes_in_the_files_the_state_or_the_marker(tmp_path, monkeypatch):
    calls = []
    fake_table(monkeypatch, calls)
    cfg, tracks, out = history_setup(tmp_path)
    assert cli.main(args(cfg, tracks, out)) == 0
    assert {(c[0], c[2]) for c in calls} == {('sea_ice', None), ('waves', None)}
    ice = open(os.path.join(out, 'VOY01/satellite_and_argo_data/bremen_amsr2/sea_ice/sea_ice_2026-01-11.csv')).read()
    assert 'fake sea_ice [backfilled]\n' in ice and 'valid-on-day' not in ice
    assert 'valid-on-day' not in open(os.path.join(out, '.history_state/VOY01.json')).read()
    assert 'valid-on-day' not in open(os.path.join(out, 'VOY01/satellite_and_argo_data/BACKFILLED.txt')).read()


def test_a_missing_day_is_written_empty_and_said_so_in_the_run(tmp_path, monkeypatch, capsys):
    calls = []
    fake_table(monkeypatch, calls, missing_days=('2026-01-11',))
    cfg, tracks, out = history_setup(tmp_path)
    assert cli.main(args(cfg, tracks, out, '--valid-on-day')) == 0
    said = capsys.readouterr().out
    assert 'sea_ice ok: 1 (no field for the day, row empty)' in said
    assert 'sea_ice: 1 sample(s) had no field valid on their day: the rows are empty (no other day was used)' in said
    ice = open(os.path.join(out, 'VOY01/satellite_and_argo_data/bremen_amsr2/sea_ice/sea_ice_2026-01-11.csv')).read().splitlines()
    assert ice[1].split(',')[2] == ''


def test_one_folder_never_mixes_the_two_kinds_of_run(tmp_path, monkeypatch, capsys):
    calls = []
    fake_table(monkeypatch, calls)
    cfg, tracks, out = history_setup(tmp_path)
    assert cli.main(args(cfg, tracks, out)) == 0
    capsys.readouterr()
    n = len(calls)
    assert cli.main(args(cfg, tracks, out, '--valid-on-day')) == 1
    assert 'without --valid-on-day' in capsys.readouterr().out and len(calls) == n
    (tmp_path / 'two').mkdir()
    cfg2, tracks2, out2 = history_setup(tmp_path / 'two')
    assert cli.main(args(cfg2, tracks2, out2, '--valid-on-day')) == 0
    assert cli.main(args(cfg2, tracks2, out2)) == 1
    assert 'with --valid-on-day' in capsys.readouterr().out
    assert cli.main(args(cfg2, tracks2, out2, '--valid-on-day')) == 0           # the same kind again is a normal resume


def test_a_live_run_never_passes_the_flag(tmp_path):
    seen = {}

    def product(now, pos, net, **k):
        seen.update(k)
        return []
    registry.PRODUCTS['sea_ice'], keep = product, registry.PRODUCTS['sea_ice']
    try:
        voyage_dir = tmp_path / 'V'
        voyage_dir.mkdir()
        runner.run(NOW, 'V', str(tmp_path), ['sea_ice'], {}, position=lambda d, t: POS, net=object())
    finally:
        registry.PRODUCTS['sea_ice'] = keep
    assert 'valid_on_day' not in seen and 'as_of' not in seen
