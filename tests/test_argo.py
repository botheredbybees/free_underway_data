"""Argo core and biogeochemical profiles, ported from the satellite and Argo sidecar tests. Fakes only: no network."""
import datetime as dt

import pytest

from free_underway_data.errors import ProductError
from free_underway_data.sources import argo
from free_underway_data.sources.argo import (ARGO_BGC_COLUMNS, ARGO_BGC_LEVEL_COLUMNS, KNOWN_ARGO_PLATFORM_TYPES, fetch_argo,
                                             fetch_argo_bgc, longitude_ranges)

UTC = dt.timezone.utc


NOW = dt.datetime(2026, 11, 27, 19, 45, tzinfo=UTC)


POS = (dt.datetime(2026, 11, 27, 19, 18, tzinfo=UTC), -43.26912, 147.56167)


def test_argo_options_change_the_search_radius_and_days(monkeypatch):
    seen = {}

    def spy(now, lat, lon, net, radius_km=300.0, days=10, dataset="ArgoFloats"):
        seen.update(radius_km=radius_km, days=days)
        return []
    monkeypatch.setattr(argo, "argo_profiles_in_range", spy)
    argo.fetch_argo(NOW, POS, None, state={}, options={"radius_km": 120, "days": 3})
    assert seen == {"radius_km": 120, "days": 3}
    argo.fetch_argo(NOW, POS, None, state={})
    assert seen == {"radius_km": 300.0, "days": 10}
def test_longitude_ranges_handle_the_dateline():
    assert longitude_ranges(147.0, 5.0) == [(142.0, 152.0)]
    assert longitude_ranges(178.0, 5.0) == [(173.0, 180.0), (-180.0, -177.0)]
    assert longitude_ranges(-178.0, 5.0) == [(177.0, 180.0), (-180.0, -173.0)]
    assert longitude_ranges(0.0, 200.0) == [(-180.0, 180.0)]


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


ARGO_LIST = ('platform_number,cycle_number,time,latitude,longitude,platform_type,wmo_inst_type,data_mode\n'
             ',,UTC,degrees_north,degrees_east,,,\n'
             '5905558,104,2026-11-26T13:37:20Z,-44.13,148.56,APEX,846,A\n'
             '1902027,368,2026-11-18T15:29:53Z,-45.31,145.66,ARVOR,844,A\n'
             '7777777,5,2026-11-26T01:00:00Z,-60.0,10.0,SOLO_II,853,R\n'
             '8888888,,2026-11-26T01:00:00Z,-43.5,147.5,APEX,846,R\n')


ARGO_LEVELS = ('pres,temp,temp_qc,psal,psal_qc\ndecibar,degree_C,,PSU,\n0.3,15.718,1,34.968,1\n1.5,15.5,1,34.97,1\n')


def argo_net():
    return FakeNet([('distinct', ARGO_LIST), ('orderBy', ARGO_LEVELS)])


def only(rows, sub):
    """The row dicts of one product from a fetcher's [(product, columns, row)] list."""
    return [r[2] for r in rows if r[0] == sub]


def test_argo_lists_profiles_in_range_once_and_keeps_distance_order():
    state = {}
    rows = fetch_argo(NOW, POS, argo_net(), state=state)
    summary = only(rows, 'argo')
    assert [r['platform_number'] for r in summary] == ['5905558', '1902027']      # the far one and the cycle-less one are out
    first = summary[0]
    assert 120 < float(first['distance_km']) < 130
    assert first['pres_dbar'] == '0.3' and first['temp_degC'] == '15.718' and first['temp_qc'] == '1'
    assert first['platform_type'] == 'APEX' and first['wmo_inst_type'] == '846' and first['data_mode'] == 'A'
    assert summary[1]['platform_type'] == 'ARVOR'
    assert state['argo_last_in_range'] == 2 and state['argo_last_new'] == 2
    again = fetch_argo(NOW, POS, argo_net(), state=state)
    assert again == [] and state['argo_last_new'] == 0                            # already listed: not written twice


def test_argo_writes_every_level_of_each_profile_from_one_query():
    net = argo_net()
    rows = fetch_argo(NOW, POS, net, state={})
    levels = only(rows, 'argo_levels')
    assert len(levels) == 4                                                       # 2 profiles x the 2 levels in the fixture
    assert [(r['platform_number'], r['pres_dbar']) for r in levels] == [
        ('5905558', '0.3'), ('5905558', '1.5'), ('1902027', '0.3'), ('1902027', '1.5')]
    assert levels[0]['cycle_number'] == '104' and levels[0]['profile_time_utc'] == '2026-11-26T13:37:20Z'
    assert levels[0]['temp_degC'] == '15.718' and levels[0]['psal_psu'] == '34.968' and levels[0]['temp_qc'] == '1'
    assert levels[0]['temp_adjusted_degC'] == ''                                  # not in this fixture: blank, not borrowed
    assert sum('orderBy' in u for u in net.urls) == 2                             # one query per profile, not two
    assert all('pres%3C=' not in u for u in net.urls if 'orderBy' in u)           # no depth limit on the level query


def test_argo_summary_row_is_blank_when_the_shallowest_sample_is_deeper_than_15_dbar():
    deep = ('pres,temp,temp_qc,psal,psal_qc\ndecibar,degree_Celsius,,PSU,\n40.0,12.1,1,35.1,1\n60.0,11.9,1,35.1,1\n')
    rows = fetch_argo(NOW, POS, FakeNet([('distinct', ARGO_LIST), ('orderBy', deep)]), state={})
    first = only(rows, 'argo')[0]
    assert first['temp_degC'] == '' and first['pres_dbar'] == ''
    assert len(only(rows, 'argo_levels')) == 4                                    # but the levels are all there


ARGO_COLUMNS_BEFORE = ['first_seen_utc', 'ship_time_utc', 'ship_latitude', 'ship_longitude', 'platform_number', 'cycle_number',
                       'profile_time_utc', 'profile_age_days', 'profile_latitude', 'profile_longitude', 'distance_km',
                       'platform_type', 'wmo_inst_type', 'data_mode', 'pres_dbar', 'temp_degC', 'temp_qc', 'psal_psu',
                       'psal_qc', 'source']
ADJUSTED_KEYS = ('temp_adjusted_degC', 'psal_adjusted_psu', 'temp_adjusted_qc', 'psal_adjusted_qc')
ADJUSTED_LEVELS = ('pres,temp,temp_qc,psal,psal_qc,temp_adjusted,temp_adjusted_qc,psal_adjusted,psal_adjusted_qc\n'
                   'decibar,degree_C,,PSU,,degree_C,,PSU,\n'
                   '0.3,15.718,1,34.968,1,15.7184,1,34.9686,2\n1.5,15.5,1,34.97,1,15.4,1,34.9,1\n')
REALTIME_LEVELS = ('pres,temp,temp_qc,psal,psal_qc,temp_adjusted,temp_adjusted_qc,psal_adjusted,psal_adjusted_qc\n'
                   'decibar,degree_C,,PSU,,degree_C,,PSU,\n0.3,15.718,1,34.968,1,NaN,,NaN,\n')


def test_argo_summary_columns_are_unchanged():
    assert argo.ARGO_COLUMNS == ARGO_COLUMNS_BEFORE


def test_argo_summary_row_carries_the_adjusted_values_of_the_same_level_as_the_raw_ones():
    rows = fetch_argo(NOW, POS, FakeNet([('distinct', ARGO_LIST), ('orderBy', ADJUSTED_LEVELS)]), state={})
    first = only(rows, 'argo')[0]
    assert first['pres_dbar'] == '0.3' and first['temp_degC'] == '15.718'
    assert first['temp_adjusted_degC'] == '15.718' and first['psal_adjusted_psu'] == '34.969'      # 3 decimals, as the raw ones
    assert first['temp_adjusted_qc'] == '1' and first['psal_adjusted_qc'] == '2'                   # from 0.3 dbar, not 1.5


def test_argo_realtime_profile_has_no_adjusted_values():
    rows = fetch_argo(NOW, POS, FakeNet([('distinct', ARGO_LIST), ('orderBy', REALTIME_LEVELS)]), state={})
    first = only(rows, 'argo')[0]
    assert first['temp_degC'] == '15.718'
    for k in ADJUSTED_KEYS:
        assert first[k] in ('', None)


def test_argo_summary_csv_has_the_old_header_and_cell_count(tmp_path):
    from free_underway_data.writer import append_rows
    rows = fetch_argo(NOW, POS, FakeNet([('distinct', ARGO_LIST), ('orderBy', ADJUSTED_LEVELS)]), state={})
    row = only(rows, 'argo')[0]
    path = str(tmp_path / 'argo' / 'argo_profiles_nearby_2026-11-27.csv')
    append_rows(path, argo.ARGO_COLUMNS, [row])
    header, data = open(path).read().splitlines()
    assert header.split(',') == ARGO_COLUMNS_BEFORE
    assert len(data.split(',')) == len(ARGO_COLUMNS_BEFORE)
    assert '15.7184' not in data and '34.969' not in data


def test_argo_adjusted_values_with_no_raw_temperature_level_within_15_dbar_are_blank():
    deep = ADJUSTED_LEVELS.replace('0.3,15.718', '40.0,15.718').replace('\n1.5,', '\n60.0,')
    rows = fetch_argo(NOW, POS, FakeNet([('distinct', ARGO_LIST), ('orderBy', deep)]), state={})
    first = only(rows, 'argo')[0]
    assert first['temp_degC'] == '' and not any(first.get(k) for k in ADJUSTED_KEYS)


def test_argo_no_profiles_is_not_an_error():
    net = FakeNet([('distinct', ProductError('HTTP 404 from x: Your query produced no matching results'))])
    assert fetch_argo(NOW, POS, net, state={}) == []


def test_argo_missing_levels_gives_a_row_with_empty_values():
    net = FakeNet([('distinct', ARGO_LIST),
                   ('orderBy', ProductError('HTTP 404 from x: no matching results'))])
    rows = fetch_argo(NOW, POS, net, state={})
    summary = only(rows, 'argo')
    assert summary[0]['temp_degC'] == '' and summary[0]['platform_number'] == '5905558'
    assert only(rows, 'argo_levels') == []


def test_argo_notes_a_float_model_that_is_not_in_the_catalogue_suite():
    unknown = ARGO_LIST.replace('SOLO_II', 'BRAND_NEW_FLOAT').replace('5905558,104,2026-11-26T13:37:20Z,-44.13,148.56,APEX',
                                                                       '5905558,104,2026-11-26T13:37:20Z,-44.13,148.56,SHINY_NEW')
    state = {}
    fetch_argo(NOW, POS, FakeNet([('distinct', unknown), ('orderBy', ARGO_LEVELS)]), state=state)
    assert state['notes']['argo'] == 'new Argo platform type not in the known list: SHINY_NEW'
    assert 'SHINY_NEW' in state['argo_platform_types_seen']
    state['notes'].clear()
    fetch_argo(NOW + dt.timedelta(hours=1), POS, FakeNet([('distinct', unknown), ('orderBy', ARGO_LEVELS)]), state=state)
    assert 'argo' not in state['notes']                                           # noted once, not every run


def test_catalogue_suite_matches_the_float_models_seen_worldwide():
    assert len(KNOWN_ARGO_PLATFORM_TYPES) == 23
    assert {'APEX', 'ARVOR', 'NAVIS_EBR', 'SOLO_II', 'S2A', 'ALTO', 'SOLO_D', 'SOLO_D_MRV'} <= KNOWN_ARGO_PLATFORM_TYPES


def test_argo_seen_list_is_capped(monkeypatch):
    monkeypatch.setattr(argo, 'ARGO_SEEN_KEEP', 3)
    state = {'argo_seen': [f'p:{i}' for i in range(10)]}
    fetch_argo(NOW, POS, argo_net(), state=state)
    assert len(state['argo_seen']) == 3


BGC_LIST = ('platform_number,cycle_number,time,latitude,longitude,platform_type,wmo_inst_type\n'
            ',,UTC,degrees_north,degrees_east,,\n'
            '5907054,96,2026-11-26T05:00:00Z,-44.0,148.0,APEX,846\n')


BGC_LEVELS = ('pres,temp,temp_qc,psal,psal_qc,doxy,doxy_qc,nitrate,nitrate_qc,ph_in_situ_total,ph_in_situ_total_qc,chla,'
              'chla_qc,bbp700,bbp700_qc,downwelling_par,downwelling_par_qc\n'
              'decibar,degree_Celsius,,psu,,micromole/kg,,micromole/kg,,dimensionless,,mg/m3,,m-1,,microMoleQuanta/m^2/sec,\n'
              '4.4,8.595,1,34.314,1,NaN, ,NaN, ,NaN, ,NaN, ,NaN, ,NaN, \n'
              '7.76,8.5965,8,34.3152,8,275.09,3,11.45,3,40.5,4,0.777,3,0.0017925,1,0.575,2\n'
              '11.7,8.599,8,34.31,8,275.0,3,11.56,3,42.0,4,0.7844,3,0.001966,1,0.5747,2\n')


def bgc_net(levels=BGC_LEVELS):
    return FakeNet([('distinct', BGC_LIST), ('orderBy', levels)])


def test_argo_bgc_row_takes_each_sensors_shallowest_valid_value_with_its_flag():
    state = {}
    rows = fetch_argo_bgc(NOW, POS, bgc_net(), state=state)
    [(sub, cols, row)] = [r for r in rows if r[0] == 'argo_bgc']
    assert cols == ARGO_BGC_COLUMNS and 'data_mode' not in cols
    assert row['platform_type'] == 'APEX' and row['wmo_inst_type'] == '846'
    assert row['pres_dbar'] == '4.4' and row['temp_degC'] == '8.595' and row['temp_qc'] == '1'
    assert row['doxy_umol_kg'] == '275.09' and row['doxy_qc'] == '3'
    assert row['nitrate_umol_kg'] == '11.45' and row['chla_mg_m3'] == '0.777' and row['chla_qc'] == '3'
    assert row['ph_total'] == '40.5' and row['ph_qc'] == '4'                      # a bad value is kept with its flag
    assert row['bbp700_per_m'] == '0.0017925' and row['downwelling_par_umol_quanta_m2_s'] == '0.575'
    assert row['par_qc'] == '2' and row['source'].endswith('ArgoFloats-synthetic-BGC')
    assert state['argo_bgc_last_in_range'] == 1 and 'argo_seen' not in state       # separate from the core list


def test_argo_bgc_sensor_with_no_value_is_blank_not_borrowed():
    levels = BGC_LEVELS.replace('0.575,2', 'NaN, ').replace('0.5747,2', 'NaN, ')
    [row] = only(fetch_argo_bgc(NOW, POS, bgc_net(levels), state={}), 'argo_bgc')
    assert row['downwelling_par_umol_quanta_m2_s'] == '' and row['par_qc'] == '' and row['doxy_umol_kg'] == '275.09'


def test_argo_bgc_is_listed_once():
    state = {}
    assert len(only(fetch_argo_bgc(NOW, POS, bgc_net(), state=state), 'argo_bgc')) == 1
    assert fetch_argo_bgc(NOW, POS, bgc_net(), state=state) == []


def test_argo_bgc_refuses_unexpected_units():
    bad = BGC_LEVELS.replace('micromole/kg,,micromole/kg', 'mg/l,,micromole/kg', 1)
    with pytest.raises(ProductError, match='doxy units'):
        fetch_argo_bgc(NOW, POS, bgc_net(bad), state={})


def test_argo_bgc_and_core_use_their_own_dataset_and_fields():
    net = bgc_net()
    fetch_argo_bgc(NOW, POS, net, state={})
    assert all('ArgoFloats-synthetic-BGC' in u for u in net.urls)
    assert 'data_mode' not in net.urls[0]
    core = argo_net()
    fetch_argo(NOW, POS, core, state={})
    assert 'data_mode' in core.urls[0] and 'synthetic' not in core.urls[0]


def test_argo_bgc_writes_every_level_with_each_sensor_and_flag():
    rows = fetch_argo_bgc(NOW, POS, bgc_net(), state={})
    levels = only(rows, 'argo_bgc_levels')
    assert len(levels) == 3 and [r['pres_dbar'] for r in levels] == ['4.4', '7.76', '11.7']
    assert set(levels[0]) == set(ARGO_BGC_LEVEL_COLUMNS)
    assert levels[0]['doxy_umol_kg'] == '' and levels[0]['doxy_qc'] == ''        # this level has no oxygen
    assert levels[1]['doxy_umol_kg'] == '275.09' and levels[1]['doxy_qc'] == '3' and levels[1]['ph_qc'] == '4'
    assert levels[1]['temp_degC'] == '8.5965' and levels[1]['temp_qc'] == '8'    # an interpolated level keeps its flag 8
    assert levels[1]['bbp700_per_m'] == '0.0017925' and levels[1]['downwelling_par_umol_quanta_m2_s'] == '0.575'


# --- a failed run changes nothing in the state (final review C2) --------------------------------------------------

THREE_LIST = ('platform_number,cycle_number,time,latitude,longitude,platform_type,wmo_inst_type,data_mode\n'
              ',,UTC,degrees_north,degrees_east,,,\n'
              '5900000,1,2026-11-26T13:00:00Z,-43.30,147.60,APEX,846,A\n'
              '5900001,1,2026-11-26T13:00:00Z,-43.40,147.60,APEX,846,A\n'
              '5900002,1,2026-11-26T13:00:00Z,-43.50,147.60,APEX,846,A\n')
THREE_BGC_LIST = THREE_LIST.replace(',data_mode', '').replace(',A\n', '\n').replace('degrees_east,,,\n', 'degrees_east,,\n')


def three_net(listing, levels, fail_on='5900002', bgc=False):
    """The third profile's level query answers HTTP 503 until `fail_on` is None."""
    answers = [] if fail_on is None else [(f'platform_number=%22{fail_on}%22', ProductError('erddap.ifremer.fr: HTTP 503'))]
    return FakeNet(answers + [('distinct', listing), ('orderBy', levels)])


def test_a_failure_on_the_third_core_profile_leaves_the_state_unchanged_and_the_next_run_lists_all_three():
    state = {'argo_seen': ['1:1']}
    with pytest.raises(ProductError, match='503'):
        fetch_argo(NOW, POS, three_net(THREE_LIST, ARGO_LEVELS), state=state)
    assert state['argo_seen'] == ['1:1'] and 'argo_last_new' not in state and 'argo_last_in_range' not in state
    rows = fetch_argo(NOW, POS, three_net(THREE_LIST, ARGO_LEVELS, fail_on=None), state=state)
    assert [r['platform_number'] for r in only(rows, 'argo')] == ['5900000', '5900001', '5900002']
    assert state['argo_seen'] == ['1:1', '5900000:1', '5900001:1', '5900002:1'] and state['argo_last_new'] == 3
    assert fetch_argo(NOW, POS, three_net(THREE_LIST, ARGO_LEVELS, fail_on=None), state=state) == []


def test_a_failure_on_the_third_bgc_profile_leaves_the_state_unchanged_and_the_next_run_lists_all_three():
    state = {}
    with pytest.raises(ProductError, match='503'):
        fetch_argo_bgc(NOW, POS, three_net(THREE_BGC_LIST, BGC_LEVELS), state=state)
    assert state.get('argo_bgc_seen') == [] and 'argo_bgc_last_new' not in state and 'argo_bgc_last_in_range' not in state
    rows = fetch_argo_bgc(NOW, POS, three_net(THREE_BGC_LIST, BGC_LEVELS, fail_on=None), state=state)
    assert [r['platform_number'] for r in only(rows, 'argo_bgc')] == ['5900000', '5900001', '5900002']
    assert state['argo_bgc_seen'] == ['5900000:1', '5900001:1', '5900002:1'] and state['argo_bgc_last_new'] == 3


def test_a_bgc_units_failure_part_way_also_leaves_the_state_unchanged():
    bad = BGC_LEVELS.replace('micromole/kg,,micromole/kg', 'mg/l,,micromole/kg', 1)
    net = FakeNet([('platform_number=%225900001%22', bad), ('distinct', THREE_BGC_LIST), ('orderBy', BGC_LEVELS)])
    state = {}
    with pytest.raises(ProductError, match='units'):
        fetch_argo_bgc(NOW, POS, net, state=state)
    assert state.get('argo_bgc_seen') == []                 # the first profile was fine, the second was not


# --- the search box near the poles (final review I8) -----------------------------------------------------------------

import re
import urllib.parse

PROFILE_FIELDS = 'platform_number,cycle_number,time,latitude,longitude,platform_type,wmo_inst_type,data_mode'.split(',')


class BoxNet(FakeNet):
    """Like the real ERDDAP, answers a profile listing only with the rows inside the latitude and longitude bounds of the query."""

    def __init__(self, rows):
        super().__init__([('orderBy', ARGO_LEVELS)])
        self.rows = rows

    def get(self, url):
        q = urllib.parse.unquote(url)
        box = re.search(r'latitude>=(-?[\d.]+)&latitude<=(-?[\d.]+)&longitude>=(-?[\d.]+)&longitude<=(-?[\d.]+)', q)
        if not box:
            return super().get(url)
        self.urls.append(url)
        lat_lo, lat_hi, lon_lo, lon_hi = (float(x) for x in box.groups())
        keep = [r for r in self.rows if lat_lo <= float(r['latitude']) <= lat_hi and lon_lo <= float(r['longitude']) <= lon_hi]
        if not keep:
            raise ProductError('HTTP 404 from x: Not Found: Your query produced no matching results')
        lines = [','.join(PROFILE_FIELDS), ','.join([''] * len(PROFILE_FIELDS))] + [','.join(r[k] for k in PROFILE_FIELDS) for r in keep]
        return FakeResponse('\n'.join(lines) + '\n')


def polar_profile(platform, lat, lon):
    return {'platform_number': platform, 'cycle_number': '1', 'time': '2026-11-26T13:00:00Z', 'latitude': str(lat),
            'longitude': str(lon), 'platform_type': 'APEX', 'wmo_inst_type': '846', 'data_mode': 'A'}


@pytest.mark.parametrize('lat,far', [(88.0, (89.5, 150.0)), (89.9, (89.5, 150.0)), (-89.9, (-89.5, -150.0))])
def test_argo_near_a_pole_finds_a_profile_150_degrees_of_longitude_away_that_is_inside_the_radius(lat, far):
    net = BoxNet([polar_profile('7000001', *far)])
    got = argo.argo_profiles_in_range(NOW, lat, 0.0, net)
    assert [p['platform_number'] for p in got] == ['7000001'] and got[0]['distance_km'] <= 300


def test_the_polar_search_asks_for_the_whole_longitude_range_and_a_lower_latitude_does_not():
    net = BoxNet([])
    argo.argo_profiles_in_range(NOW, 88.0, 0.0, net)
    assert len(net.urls) == 1
    assert 'longitude>=-180.000&longitude<=180.000' in urllib.parse.unquote(net.urls[0])
    assert 'latitude<=90.000' in urllib.parse.unquote(net.urls[0])          # a latitude bound past the pole is cut at 90
    net = BoxNet([])
    argo.argo_profiles_in_range(NOW, -45.0, 150.0, net)                     # the golden position: the query is not changed
    q = urllib.parse.unquote(net.urls[0])
    assert 'latitude>=-47.698&latitude<=-42.302&longitude>=146.185&longitude<=153.815' in q and '-180' not in q


@pytest.mark.parametrize('lat,full', [(-70.0, False), (80.0, False), (86.7, False), (86.9, True), (-86.9, True)])
def test_the_whole_longitude_range_starts_where_the_300_km_circle_reaches_89_5_degrees(lat, full):
    net = BoxNet([])
    argo.argo_profiles_in_range(NOW, lat, 20.0, net)
    assert ('longitude>=-180.000&longitude<=180.000' in urllib.parse.unquote(net.urls[0])) is full


# --- the longitude half-width between 70 degrees and the pole (final review I8) ------------------------------------------

import math

from free_underway_data.util import EARTH_RADIUS_KM, haversine_km


def destination(lat, lon, bearing_deg, km):
    """The point km away from (lat, lon) along a great circle, on the sphere the package measures distances on."""
    d, b, p1, l1 = km / EARTH_RADIUS_KM, math.radians(bearing_deg), math.radians(lat), math.radians(lon)
    p2 = math.asin(math.sin(p1) * math.cos(d) + math.cos(p1) * math.sin(d) * math.cos(b))
    l2 = l1 + math.atan2(math.sin(b) * math.sin(d) * math.cos(p1), math.cos(d) - math.sin(p1) * math.sin(p2))
    return math.degrees(p2), (math.degrees(l2) + 180.0) % 360.0 - 180.0


def in_box(box, lat, lon):
    lat_lo, lat_hi, lon_ranges = box
    return lat_lo <= lat <= lat_hi and any(lo <= lon <= hi for lo, hi in lon_ranges)


@pytest.mark.parametrize('lat,radius', [(-80.0, 500.0), (-80.0, 300.0), (-85.0, 300.0), (-85.0, 500.0), (78.0, 500.0), (78.0, 300.0),
                                        (70.0, 500.0), (-70.0, 300.0), (82.0, 300.0)])
def test_the_search_box_holds_every_point_of_the_circle_at_high_latitude(lat, radius):
    box = argo.search_box(lat, 40.0, radius)
    missed = [b for b in range(0, 360, 1) if not in_box(box, *destination(lat, 40.0, b, radius))]    # exactly at the radius
    assert missed == []


@pytest.mark.parametrize('lat,radius', [(-88.0, 500.0), (86.8, 500.0), (-88.0, 300.0), (87.0, 400.0)])
def test_the_polar_whole_longitude_box_holds_every_point_of_the_circle_as_the_query_writes_it(lat, radius):
    # second review M-6: this branch had no pad and a slightly short latitude half-width, so records at the equatorward edge of the
    # circle were rounded out of the box when the query wrote its three decimals
    lat_lo, lat_hi, ranges = argo.search_box(lat, 40.0, radius)
    assert ranges == [(-180.0, 180.0)]
    lo, hi = float(f'{lat_lo:.3f}'), float(f'{lat_hi:.3f}')
    ring = [destination(lat, 40.0, b / 10, radius * 0.999999)[0] for b in range(3600)]
    assert [x for x in ring if not lo <= x <= hi] == []


def test_a_record_exactly_at_the_radius_east_of_the_ship_is_in_the_box():
    lat, radius = -80.0, 500.0
    # the bearing at which the circle reaches its largest longitude difference: cos(bearing) = sin(lat1)/... found by search
    best = max(range(0, 3600), key=lambda i: abs(destination(lat, 0.0, i / 10, radius)[1]))
    plat, plon = destination(lat, 0.0, best / 10, radius)
    assert abs(haversine_km(lat, 0.0, plat, plon) - radius) < 1e-6
    assert in_box(argo.search_box(lat, 0.0, radius), plat, plon)


def test_argo_finds_the_profile_at_the_edge_of_a_300_km_circle_at_80_south():
    edge = max(range(0, 3600), key=lambda i: abs(destination(-80.0, 0.0, i / 10, 299.5)[1]))     # where the circle reaches furthest in longitude
    plat, plon = destination(-80.0, 0.0, edge / 10, 299.5)
    net = BoxNet([polar_profile('7000002', plat, plon)])
    got = argo.argo_profiles_in_range(NOW, -80.0, 0.0, net, radius_km=300.0)
    assert [p['platform_number'] for p in got] == ['7000002']


@pytest.mark.parametrize('lat', [-69.9, -45.0, 0.0, 69.0, 69.99])
def test_below_70_degrees_the_box_is_the_old_one(lat):
    lat_lo, lat_hi, ranges = argo.search_box(lat, 10.0, 300.0)
    dlon = 300.0 / (111.2 * math.cos(math.radians(lat)))
    assert (lat_lo, lat_hi) == (lat - 300.0 / 111.2, lat + 300.0 / 111.2)
    assert ranges == [(10.0 - dlon, 10.0 + dlon)]


# --- remote values are quoted where they go into a query (final review M2) ------------------------------------------------------

def test_a_platform_number_with_an_ampersand_and_a_quote_cannot_add_a_constraint():
    net = FakeNet([('orderBy', ARGO_LEVELS)])
    argo.argo_levels('59&cycle_number>0"x', '7', net)
    [url] = net.urls
    assert url.count('&') == 3                                   # the three separators of the query, none from the value
    assert 'platform_number=%2259%26cycle_number%3E0%22x%22&cycle_number=7' in url, url


def test_a_normal_platform_number_is_asked_for_exactly_as_before():
    net = FakeNet([('orderBy', ARGO_LEVELS)])
    argo.argo_levels('5906039', '12', net)
    assert 'platform_number=%225906039%22&cycle_number=12' in net.urls[0]


# --- Argo BGC adjusted values in the profile row (InfluxDB point only) --------------------------------------------------

ARGO_BGC_COLUMNS_BEFORE = (
    ['first_seen_utc', 'ship_time_utc', 'ship_latitude', 'ship_longitude', 'platform_number', 'cycle_number', 'profile_time_utc',
     'profile_age_days', 'profile_latitude', 'profile_longitude', 'distance_km', 'platform_type', 'wmo_inst_type', 'pres_dbar',
     'temp_degC', 'temp_qc', 'psal_psu', 'psal_qc', 'doxy_umol_kg', 'doxy_qc', 'nitrate_umol_kg', 'nitrate_qc', 'ph_total', 'ph_qc',
     'chla_mg_m3', 'chla_qc', 'bbp700_per_m', 'bbp700_qc', 'downwelling_par_umol_quanta_m2_s', 'par_qc', 'source'])
ARGO_BGC_LEVEL_COLUMNS_BEFORE = [
    'platform_number', 'cycle_number', 'profile_time_utc', 'pres_dbar', 'pres_qc', 'temp_degC', 'temp_qc', 'psal_psu', 'psal_qc',
    'doxy_umol_kg', 'doxy_qc', 'nitrate_umol_kg', 'nitrate_qc', 'ph_total', 'ph_qc', 'chla_mg_m3', 'chla_qc', 'bbp700_per_m',
    'bbp700_qc', 'downwelling_par_umol_quanta_m2_s', 'par_qc']
BGC_ADJ_HEAD = ('pres,temp,temp_qc,psal,psal_qc,temp_adjusted,temp_adjusted_qc,psal_adjusted,psal_adjusted_qc,'
                'doxy,doxy_qc,doxy_adjusted,doxy_adjusted_qc,nitrate,nitrate_qc,nitrate_adjusted,nitrate_adjusted_qc,'
                'ph_in_situ_total,ph_in_situ_total_qc,ph_in_situ_total_adjusted,ph_in_situ_total_adjusted_qc,'
                'chla,chla_qc,chla_adjusted,chla_adjusted_qc,bbp700,bbp700_qc,bbp700_adjusted,bbp700_adjusted_qc,'
                'downwelling_par,downwelling_par_qc,downwelling_par_adjusted,downwelling_par_adjusted_qc\n'
                'decibar,degree_Celsius,,psu,,degree_Celsius,,psu,,micromole/kg,,micromole/kg,,micromole/kg,,micromole/kg,,'
                'dimensionless,,dimensionless,,mg/m3,,mg/m3,,m-1,,m-1,,microMoleQuanta/m^2/sec,,microMoleQuanta/m^2/sec,\n')
BGC_ADJ_LEVELS = (BGC_ADJ_HEAD
                  # 4.4 dbar: temperature and salinity only (their adjusted values are not those of the sensors' level)
                  + '4.4,8.595,1,34.314,1,8.6,1,34.32,2' + ',NaN, ' * 12 + '\n'
                  # 7.76 dbar: every sensor, adjusted values differ from the raw ones; pH has no adjusted value
                  + '7.76,8.5965,8,34.3152,8,8.7,2,34.33,1,275.09,3,276.12,1,11.45,3,11.5,2,40.5,4,NaN, ,0.777,3,0.5,2,'
                    '0.0017925,1,0.0017,1,0.575,2,0.55,1\n'
                  # 11.7 dbar: other adjusted values, which must not be taken
                  + '11.7,8.599,8,34.31,8,8.8,1,34.4,1,275.0,3,299.0,2,11.56,3,12.0,3,42.0,4,43.0,1,0.7844,3,0.9,3,'
                    '0.001966,1,0.002,2,0.5747,2,0.6,2\n')
BGC_REALTIME_LEVELS = (BGC_ADJ_HEAD + '7.76,8.5965,1,34.3152,1,NaN, ,NaN, ,275.09,3,NaN, ,11.45,3,NaN, ,40.5,4,NaN, ,0.777,3,'
                       'NaN, ,0.0017925,1,NaN, ,0.575,2,NaN, \n')
BGC_ADJUSTED_KEYS = [k for _n, c, q, _d in argo.ARGO_BGC_ADJUSTED for k in (c, q)] + [
    'temp_adjusted_degC', 'temp_adjusted_qc', 'psal_adjusted_psu', 'psal_adjusted_qc']


def test_argo_bgc_columns_are_unchanged():
    assert ARGO_BGC_COLUMNS == ARGO_BGC_COLUMNS_BEFORE
    assert ARGO_BGC_LEVEL_COLUMNS == ARGO_BGC_LEVEL_COLUMNS_BEFORE


def test_argo_bgc_asks_erddap_for_the_adjusted_fields():
    net = bgc_net(BGC_ADJ_LEVELS)
    fetch_argo_bgc(NOW, POS, net, state={})
    asked = net.urls[1].split('tabledap/')[1].split('&')[0].replace('%2C', ',').split(',')
    for f in ('temp_adjusted', 'temp_adjusted_qc', 'psal_adjusted', 'psal_adjusted_qc', 'doxy_adjusted', 'doxy_adjusted_qc',
              'nitrate_adjusted', 'nitrate_adjusted_qc', 'ph_in_situ_total_adjusted', 'ph_in_situ_total_adjusted_qc', 'chla_adjusted',
              'chla_adjusted_qc', 'bbp700_adjusted', 'bbp700_adjusted_qc', 'downwelling_par_adjusted',
              'downwelling_par_adjusted_qc'):
        assert f in asked
    assert len(asked) == len(set(asked))


def test_argo_bgc_row_carries_each_sensors_adjusted_value_and_flag_from_the_same_level_as_its_raw_value():
    [row] = only(fetch_argo_bgc(NOW, POS, bgc_net(BGC_ADJ_LEVELS), state={}), 'argo_bgc')
    assert row['doxy_umol_kg'] == '275.09' and row['doxy_adjusted_umol_kg'] == '276.12' and row['doxy_adjusted_qc'] == '1'
    assert row['nitrate_adjusted_umol_kg'] == '11.5' and row['nitrate_adjusted_qc'] == '2'
    assert row['chla_adjusted_mg_m3'] == '0.5' and row['chla_adjusted_qc'] == '2'
    assert row['bbp700_adjusted_per_m'] == '0.0017' and row['bbp700_adjusted_qc'] == '1'
    assert row['downwelling_par_adjusted_umol_quanta_m2_s'] == '0.55' and row['par_adjusted_qc'] == '1'
    assert row['ph_total'] == '40.5' and row['ph_adjusted_total'] == '' and row['ph_adjusted_qc'] == ''     # not borrowed from 11.7 dbar
    # temperature and salinity: the summary row's own level (4.4 dbar)
    assert row['pres_dbar'] == '4.4' and row['temp_degC'] == '8.595'
    assert row['temp_adjusted_degC'] == '8.6' and row['temp_adjusted_qc'] == '1'
    assert row['psal_adjusted_psu'] == '34.32' and row['psal_adjusted_qc'] == '2'


def test_argo_bgc_realtime_float_has_no_adjusted_values():
    [row] = only(fetch_argo_bgc(NOW, POS, bgc_net(BGC_REALTIME_LEVELS), state={}), 'argo_bgc')
    assert row['doxy_umol_kg'] == '275.09'
    for k in BGC_ADJUSTED_KEYS:
        assert row[k] == ''


def test_argo_bgc_csv_rows_and_header_are_the_old_ones(tmp_path):
    from free_underway_data.writer import append_rows
    rows = fetch_argo_bgc(NOW, POS, bgc_net(BGC_ADJ_LEVELS), state={})
    for sub, cols, header in (('argo_bgc', ARGO_BGC_COLUMNS, ARGO_BGC_COLUMNS_BEFORE),
                              ('argo_bgc_levels', ARGO_BGC_LEVEL_COLUMNS, ARGO_BGC_LEVEL_COLUMNS_BEFORE)):
        path = str(tmp_path / f'{sub}.csv')
        append_rows(path, cols, [r for s, _c, r in rows if s == sub])
        lines = open(path).read().splitlines()
        assert lines[0].split(',') == header
        assert all(len(line.split(',')) == len(header) for line in lines)
        assert '276.12' not in '\n'.join(lines) and '34.32' not in '\n'.join(lines)
    assert len(only(rows, 'argo_bgc_levels')) == 3
    for lr in only(rows, 'argo_bgc_levels'):
        assert set(lr) == set(ARGO_BGC_LEVEL_COLUMNS)


def test_argo_bgc_profile_with_no_levels_has_no_adjusted_values():
    [row] = only(fetch_argo_bgc(NOW, POS, FakeNet([('distinct', BGC_LIST), ('orderBy', BGC_ADJ_HEAD)]), state={}), 'argo_bgc')
    assert row['pres_dbar'] == '' and row['temp_degC'] == ''
    for k in BGC_ADJUSTED_KEYS:
        assert row[k] == ''
