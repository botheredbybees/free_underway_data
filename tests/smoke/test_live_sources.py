"""Weekly live smoke test: every source, once, against the real servers.

Run with `pytest -m network tests/smoke -q`. A test passes when the call returns without a ProductError and the rows carry
the expected columns. An empty answer is a pass where emptiness is normal (no Argo profile or drifter nearby, a cloudy
chlorophyll box). The four Copernicus tests need a free account and are skipped without one."""
import datetime as dt
import os

import pytest

from free_underway_data.errors import ProductError
from free_underway_data.net import Net
from free_underway_data.sources import argo, bremen, coastwatch, copernicus, osmc

pytestmark = pytest.mark.network

SOUTH = (-60.0, 140.0)
NORTH = (80.0, 0.0)

needs_copernicus = pytest.mark.skipif(
    not (os.environ.get("COPERNICUSMARINE_SERVICE_USERNAME") and os.environ.get("COPERNICUSMARINE_SERVICE_PASSWORD")),
    reason="COPERNICUSMARINE_SERVICE_USERNAME and COPERNICUSMARINE_SERVICE_PASSWORD are not set (free Copernicus Marine account)",
)


def now():
    return dt.datetime.now(dt.timezone.utc)


def fix(lat, lon, t):
    return (t, lat, lon)


def check_rows(results, product, columns):
    """One (name, columns, row) result: the right product, the right column list and a value for every column key."""
    assert len(results) == 1
    name, cols, row = results[0]
    assert name == product
    assert list(cols) == list(columns)
    missing = [c for c in columns if c not in row]
    assert not missing, f"row lacks columns {missing}"
    return row


@pytest.mark.parametrize("hemisphere,where", [("antarctic", SOUTH), ("arctic", NORTH)])
def test_sea_ice(tmp_path, hemisphere, where):
    t = now()
    results = bremen.fetch_sea_ice(t, fix(*where, t), Net(), cache_dir=str(tmp_path), options={"hemisphere": hemisphere})
    row = check_rows(results, "sea_ice", bremen.SEA_ICE_COLUMNS)
    assert row["product_valid_date"]


def test_sst_mur():
    t = now()
    row = check_rows(coastwatch.fetch_sst(t, fix(*SOUTH, t), Net()), "sst_mur", coastwatch.SST_COLUMNS)
    assert row["product_valid_time_utc"]


def test_chlorophyll_noaa20():
    t = now()
    # Cloud gives empty values, which is a pass: only a ProductError or a missing column fails.
    row = check_rows(coastwatch.fetch_ocean_colour(t, fix(*SOUTH, t), Net()), "chlorophyll_noaa20", coastwatch.CHL_COLUMNS)
    assert row["product_valid_time_utc"]


@pytest.mark.parametrize("where", [SOUTH, NORTH])
def test_argo_core(where):
    profiles = argo.argo_profiles_in_range(now(), where[0], where[1], Net())      # an empty list is a pass
    for p in profiles:
        for key in ("platform_number", "cycle_number", "time", "latitude", "longitude", "distance_km"):
            assert key in p


def test_argo_bgc():
    profiles = argo.argo_profiles_in_range(now(), SOUTH[0], SOUTH[1], Net(), dataset=argo.ARGO_BGC_DATASET)
    for p in profiles:
        for key in ("platform_number", "cycle_number", "time", "distance_km"):
            assert key in p


@pytest.mark.parametrize("where", [SOUTH, NORTH])
def test_drifters(where):
    fixes = osmc.drifter_fixes_in_range(now(), where[0], where[1], Net())         # an empty list is a pass
    for f in fixes:
        for key in ("platform_code", "time", "latitude", "longitude", "distance_km"):
            assert key in f


@needs_copernicus
def test_copernicus_currents_sea_level():
    t = now()
    check_rows(copernicus.fetch_currents_sea_level(t, fix(*SOUTH, t), None), "currents_sea_level", copernicus.CURRENTS_COLUMNS)


@needs_copernicus
def test_copernicus_waves():
    t = now()
    check_rows(copernicus.fetch_waves(t, fix(*SOUTH, t), None), "waves", copernicus.WAVES_COLUMNS)


@needs_copernicus
def test_copernicus_chlorophyll():
    t = now()
    check_rows(copernicus.fetch_chlorophyll_copernicus(t, fix(*SOUTH, t), None), "chlorophyll_copernicus",
               copernicus.CHL_CMEMS_COLUMNS)


@needs_copernicus
def test_copernicus_sst_ostia():
    t = now()
    check_rows(copernicus.fetch_sst_ostia(t, fix(*SOUTH, t), None), "sst_ostia", copernicus.SST_OSTIA_COLUMNS)
