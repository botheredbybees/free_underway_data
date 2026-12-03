"""Argo and drifter rows say how close to the ship they are, in space and in time: `distance_km`, and in the InfluxDB points
`lag_from_ship_hours` too. Known positions and times in, the expected numbers out; the distance is worked out here by hand."""
import math

import pytest

from free_underway_data.sinks import influx
from free_underway_data.sources.argo import fetch_argo
from free_underway_data.sources.osmc import fetch_drifters

from test_argo import NOW, POS, argo_net, only
from test_osmc import DRIFT_NOW, drifter_net


def great_circle_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * 6371.0088 * math.asin(math.sqrt(a))


def fields_of(line):
    return dict(f.split('=', 1) for f in line.split(' ')[1].split(','))


def test_every_argo_summary_row_has_the_true_distance_to_the_ship():
    for row in only(fetch_argo(NOW, POS, argo_net(), state={}), 'argo'):
        want = great_circle_km(POS[1], POS[2], float(row['profile_latitude']), float(row['profile_longitude']))
        assert float(row['distance_km']) == pytest.approx(want, abs=0.06)


def test_every_drifter_row_has_the_true_distance_to_the_ship():
    rows = only(fetch_drifters(DRIFT_NOW, POS, drifter_net(), state={}), 'drifters')
    assert rows
    for row in rows:
        want = great_circle_km(POS[1], POS[2], float(row['latitude']), float(row['longitude']))
        assert float(row['distance_km']) == pytest.approx(want, abs=0.06)


def test_a_drifter_fix_three_hours_before_the_ship_fix_has_a_lag_of_three_hours():
    # ship fix 19:18; the buoy's fixes are 17:00 and 18:00 (so 2.3 h and 1.3 h before it); the run was later, at 20:25
    rows = only(fetch_drifters(DRIFT_NOW, POS, drifter_net(), state={}), 'drifters')
    lags = {r['obs_time_utc']: fields_of(influx.line_for_row('drifters', r, 'V'))['lag_from_ship_hours'] for r in rows}
    assert lags['2026-11-27T17:00:00Z'] == '2.3' and lags['2026-11-27T18:00:00Z'] == '1.3'
    assert all('distance_km' in fields_of(influx.line_for_row('drifters', r, 'V')) for r in rows)


def test_an_argo_profile_older_than_the_ship_fix_has_a_positive_lag_and_a_later_one_a_negative_lag():
    row = {'ship_time_utc': '2026-11-27T19:18:00Z', 'profile_time_utc': '2026-11-25T19:18:00Z', 'platform_number': '1',
           'distance_km': '20', 'temp_degC': '5'}
    assert fields_of(influx.line_for_row('argo', row, 'V'))['lag_from_ship_hours'] == '48.0'
    assert fields_of(influx.line_for_row('argo_bgc', row, 'V'))['lag_from_ship_hours'] == '48.0'
    later = dict(row, profile_time_utc='2026-11-27T19:48:00Z')
    assert fields_of(influx.line_for_row('argo', later, 'V'))['lag_from_ship_hours'] == '-0.5'


def test_a_row_with_no_ship_time_or_no_observation_time_has_no_lag_field_and_the_other_products_never_have_one():
    row = {'ship_time_utc': '', 'profile_time_utc': '2026-11-25T19:18:00Z', 'platform_number': '1', 'distance_km': '20'}
    assert 'lag_from_ship_hours' not in fields_of(influx.line_for_row('argo', row, 'V'))
    assert influx.lag_from_ship_hours('2026-11-27T19:18:00Z', 'not a time') is None
    levels = {'ship_time_utc': '2026-11-27T19:18:00Z', 'profile_time_utc': '2026-11-25T19:18:00Z', 'pres_dbar': '5', 'temp_degC': '4',
              'platform_number': '1'}
    assert 'lag_from_ship_hours' not in influx.line_for_row('argo_levels', levels, 'V')


def test_the_lag_in_a_backfilled_point_is_the_one_a_run_wrote(tmp_path):
    from free_underway_data import registry
    from free_underway_data.sources.argo import ARGO_COLUMNS
    from free_underway_data.writer import append_rows, day_file
    row = {'ship_time_utc': '2026-11-27T19:18:00Z', 'profile_time_utc': '2026-11-27T01:00:00Z', 'platform_number': '1', 'distance_km': '3',
           'cycle_number': '4', 'temp_degC': '5'}
    append_rows(day_file(str(tmp_path), 'argo', NOW), ARGO_COLUMNS, [row])
    [backfilled] = [l for l in influx.backfill_lines(str(tmp_path), 'V', registry.FILES) if l.startswith('argo_profiles,')]
    assert backfilled == influx.line_for_row('argo', row, 'V')
    assert fields_of(backfilled)['lag_from_ship_hours'] == '18.3'
