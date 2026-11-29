"""Copernicus Marine products, ported from the satellite and Argo sidecar tests. Fakes only: no network."""
import datetime as dt

import numpy as np
import pytest
import xarray as xr

from free_underway_data.errors import ProductError
from free_underway_data.sources.copernicus import (CURRENTS_COLUMNS, cmems_latest_point, cmems_open, fetch_chlorophyll_copernicus,
                                                   fetch_currents_sea_level, fetch_sst_ostia, fetch_waves)


UTC = dt.timezone.utc


NOW = dt.datetime(2026, 11, 27, 19, 45, tzinfo=UTC)


POS = (dt.datetime(2026, 11, 27, 19, 18, tzinfo=UTC), -43.26912, 147.56167)


def fake_dataset(values, units=None, times=('2026-11-25', '2026-11-26', '2026-11-27')):
    """values: {var: [per time]} on a 2x2 grid, same value in every cell."""
    t = np.array(times, dtype='datetime64[ns]')
    data = {}
    for v, series in values.items():
        arr = np.array(series, dtype=float)[:, None, None] * np.ones((len(times), 2, 2))
        data[v] = (('time', 'latitude', 'longitude'), arr, {'units': (units or {}).get(v, '')})
    return xr.Dataset(data, coords={'time': t, 'latitude': [-43.3, -43.2], 'longitude': [147.5, 147.6]})


def test_latest_point_skips_trailing_all_nan_times():
    ds = fake_dataset({'a': [1.0, 2.0, np.nan]})
    valid, vals, _ = cmems_latest_point(ds, ['a'], -43.27, 147.56)
    assert valid == dt.datetime(2026, 11, 26, tzinfo=UTC) and vals == {'a': 2.0}


def test_latest_point_partial_values_keep_the_missing_one_empty():
    ds = fake_dataset({'a': [1.0, 2.0, 3.0], 'b': [1.0, 2.0, np.nan]})
    valid, vals, _ = cmems_latest_point(ds, ['a', 'b'], -43.27, 147.56)
    assert valid.day == 27 and vals == {'a': 3.0, 'b': None}


def test_latest_point_with_no_value_in_the_window_gives_the_newest_time_and_empty_values():
    valid, vals, _ = cmems_latest_point(fake_dataset({'a': [np.nan] * 3}), ['a'], -43.27, 147.56)
    assert valid == dt.datetime(2026, 11, 27, tzinfo=UTC) and vals == {'a': None}


def test_latest_point_with_no_time_steps_is_an_error():
    ds = fake_dataset({'a': [1.0, 2.0, 3.0]}).isel(time=slice(0, 0))
    with pytest.raises(ProductError, match='no time steps'):
        cmems_latest_point(ds, ['a'], -43.27, 147.56)


def test_waves_in_a_port_write_a_row_with_empty_values():
    ds = fake_dataset({'VHM0': [np.nan] * 3, 'VMDR': [np.nan] * 3})
    [(sub, _, row)] = fetch_waves(NOW, POS, None, open_fn=lambda *a, **k: ds)
    assert sub == 'waves' and row['sig_wave_height_m'] == '' and row['mean_wave_direction_from_deg'] == ''
    assert row['product_valid_time_utc'] == '2026-11-27T00:00:00Z'


def test_currents_on_land_write_a_row_with_empty_values_and_no_direction():
    ds = fake_dataset({'adt': [np.nan] * 3, 'sla': [np.nan] * 3, 'ugos': [np.nan] * 3, 'vgos': [np.nan] * 3})
    [(_, _, row)] = fetch_currents_sea_level(NOW, POS, None, open_fn=lambda *a, **k: ds)
    assert row['adt_m'] == '' and row['geostrophic_speed_m_s'] == '' and row['geostrophic_direction_to_deg'] == ''


def test_ostia_with_no_value_skips_the_unit_conversion():
    ds = fake_dataset({'analysed_sst': [np.nan] * 3, 'sea_ice_fraction': [np.nan] * 3}, units={'analysed_sst': 'kelvin'})
    [(_, _, row)] = fetch_sst_ostia(NOW, POS, None, open_fn=lambda *a, **k: ds)
    assert row['sst_degC'] == '' and row['sea_ice_fraction'] == ''


def test_currents_row_speed_and_direction():
    ds = fake_dataset({'adt': [0.4, 0.4, 0.47], 'sla': [0, 0, -0.003], 'ugos': [0, 0, 0.1], 'vgos': [0, 0, 0.1]})
    [(sub, cols, row)] = fetch_currents_sea_level(NOW, POS, None, open_fn=lambda *a, **k: ds)
    assert sub == 'currents_sea_level' and cols == CURRENTS_COLUMNS
    assert row['geostrophic_speed_m_s'] == '0.141' and row['geostrophic_direction_to_deg'] == '45'
    assert row['adt_m'] == '0.47' and row['product_valid_time_utc'] == '2026-11-27T00:00:00Z'
    assert row['product_age_days'] == '0.82'


def test_currents_zero_speed_has_no_direction():
    ds = fake_dataset({'adt': [0, 0, 0], 'sla': [0, 0, 0], 'ugos': [0, 0, 0], 'vgos': [0, 0, 0]})
    [(_, _, row)] = fetch_currents_sea_level(NOW, POS, None, open_fn=lambda *a, **k: ds)
    assert row['geostrophic_speed_m_s'] == '0' and row['geostrophic_direction_to_deg'] == ''


def test_waves_row():
    ds = fake_dataset({'VHM0': [1, 1, 1.2], 'VMDR': [150, 150, 158.51]})
    [(sub, _, row)] = fetch_waves(NOW, POS, None, open_fn=lambda *a, **k: ds)
    assert sub == 'waves' and row['sig_wave_height_m'] == '1.2' and row['mean_wave_direction_from_deg'] == '159'


def test_chlorophyll_copernicus_row():
    ds = fake_dataset({'CHL': [0.5, 0.611, np.nan]})
    [(sub, _, row)] = fetch_chlorophyll_copernicus(NOW, POS, None, open_fn=lambda *a, **k: ds)
    assert sub == 'chlorophyll_copernicus' and row['chlor_a_mg_m3'] == '0.611'
    assert row['product_valid_time_utc'] == '2026-11-26T00:00:00Z'


def test_ostia_converts_kelvin_and_checks_units():
    ds = fake_dataset({'analysed_sst': [288.0, 288.5, 288.65], 'sea_ice_fraction': [0, 0, 0]},
                      units={'analysed_sst': 'kelvin'})
    [(sub, _, row)] = fetch_sst_ostia(NOW, POS, None, open_fn=lambda *a, **k: ds)
    assert sub == 'sst_ostia' and row['sst_degC'] == '15.5' and row['sea_ice_fraction'] == '0'
    bad = fake_dataset({'analysed_sst': [1, 1, 1], 'sea_ice_fraction': [0, 0, 0]}, units={'analysed_sst': 'furlongs'})
    with pytest.raises(ProductError, match='units'):
        fetch_sst_ostia(NOW, POS, None, open_fn=lambda *a, **k: bad)


def test_cmems_open_needs_the_account_and_the_package(monkeypatch):
    monkeypatch.delenv('COPERNICUSMARINE_SERVICE_USERNAME', raising=False)
    monkeypatch.delenv('COPERNICUSMARINE_SERVICE_PASSWORD', raising=False)
    with pytest.raises(ProductError):                # either not installed (3.8 here) or not set: both a ProductError
        cmems_open('ds', ['v'], -43.0, 147.0, NOW)


@pytest.mark.parametrize('u,v,degrees', [(0.0, 1.0, '0'), (1.0, 0.0, '90'), (0.0, -1.0, '180'), (-1.0, 0.0, '270')])
def test_the_current_direction_is_the_compass_direction_the_water_flows_toward(u, v, degrees):
    """u is the eastward and v the northward component: v up is north (0), u east is 90, v down is south (180), u west is 270.
    A test with u equal to v cannot tell atan2(u, v) from atan2(v, u); these four can."""
    ds = fake_dataset({'adt': [0, 0, 0], 'sla': [0, 0, 0], 'ugos': [0, 0, u], 'vgos': [0, 0, v]})
    [(_, _, row)] = fetch_currents_sea_level(NOW, POS, None, open_fn=lambda *a, **k: ds)
    assert row['geostrophic_direction_to_deg'] == degrees and row['geostrophic_speed_m_s'] == '1'
