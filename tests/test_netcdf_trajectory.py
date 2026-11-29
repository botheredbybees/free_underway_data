import csv
from pathlib import Path

import netCDF4
import numpy as np

from free_underway_data.sinks import netcdf


def write_sst_csv(folder: Path, rows):
    d = folder / "noaa_coastwatch" / "sst_mur"
    d.mkdir(parents=True)
    cols = ["run_time_utc", "ship_time_utc", "ship_latitude", "ship_longitude", "product_valid_time_utc",
            "product_age_days", "sst_degC", "sst_box_mean_degC", "sea_ice_fraction", "box_cells", "source"]
    with open(d / "sst_mur_2026-11-27.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        w.writerows(rows)


ROWS = [
    ["2026-11-27T20:00:00Z", "2026-11-27T19:58:00Z", "-60.5", "140.25", "2026-11-26T09:00:00Z", "1.46", "1.234", "1.3", "0.1", "9", "MUR"],
    ["2026-11-27T23:00:00Z", "2026-11-27T22:58:00Z", "-60.6", "140.30", "2026-11-26T09:00:00Z", "1.58", "", "", "", "9", "MUR"],
]


def test_trajectory_file_round_trips_values_and_keeps_gaps_as_fill(tmp_path):
    folder = tmp_path / "satellite_and_argo_data"
    write_sst_csv(folder, ROWS)
    out = netcdf.build_product(str(folder), "TEST01", "sst_mur", {"institution": "I", "creator_name": "C", "platform": "P"})
    with netCDF4.Dataset(out) as ds:
        assert ds.featureType == "trajectory" and "CF-1.8" in ds.Conventions
        assert ds.dimensions["obs"].size == 2
        sst = ds["sst"][:]
        assert float(sst[0]) == 1.234 and np.ma.is_masked(sst[1]) or np.isnan(sst[1])
        assert float(ds["latitude"][1]) == -60.6
        assert ds["product_age_days"][0] == np.float32(1.46) or abs(float(ds["product_age_days"][0]) - 1.46) < 1e-5
        assert ds["time"].units.startswith("seconds since 1970-01-01")
        assert ds["sst"].units == "degree_Celsius" and ds["sst"].valid_max == 40.0
        assert ds["sst"].coordinates == "time latitude longitude"
        assert ds["trajectory"].cf_role == "trajectory_id"


def test_file_is_written_atomically_and_rebuilt_idempotently(tmp_path):
    folder = tmp_path / "satellite_and_argo_data"
    write_sst_csv(folder, ROWS)
    a = netcdf.build_product(str(folder), "TEST01", "sst_mur", {})
    assert not list(Path(a).parent.glob("*.tmp"))
    b = netcdf.build_product(str(folder), "TEST01", "sst_mur", {})
    assert a == b


def test_a_product_with_no_csv_yet_writes_no_file(tmp_path):
    (tmp_path / "satellite_and_argo_data").mkdir()
    assert netcdf.build_product(str(tmp_path / "satellite_and_argo_data"), "T", "waves", {}) is None


def test_values_are_written_unchanged_even_outside_valid_range(tmp_path):
    folder = tmp_path / "satellite_and_argo_data"
    rows = [list(r) for r in ROWS]
    rows[0][6] = "99.123456789"          # outside valid_max: still written as is
    write_sst_csv(folder, rows)
    out = netcdf.build_product(str(folder), "TEST01", "sst_mur", {})
    with netCDF4.Dataset(out) as ds:
        ds.set_auto_mask(False)          # readers mask values outside valid_min/valid_max; the stored value is what is checked
        assert float(ds["sst"][0]) == 99.123456789


def test_rows_are_sorted_by_ship_time(tmp_path):
    folder = tmp_path / "satellite_and_argo_data"
    write_sst_csv(folder, [ROWS[1], ROWS[0]])
    out = netcdf.build_product(str(folder), "TEST01", "sst_mur", {})
    with netCDF4.Dataset(out) as ds:
        assert float(ds["latitude"][0]) == -60.5 and float(ds["latitude"][1]) == -60.6


def test_to_chars_gives_fixed_width_characters_padded_with_nul_and_does_not_need_netcdf4_helpers():
    from free_underway_data.sinks.netcdf import to_chars
    out = to_chars([b"ab", b"c", b""], 3)
    assert out.shape == (3, 3) and out.dtype == np.dtype("S1")
    assert [b"".join(row).rstrip(b"\x00") for row in out.tolist()] == [b"ab", b"c", b""]
    assert out[0].tolist() == [b"a", b"b", b""]            # numpy shows the NUL pad as an empty byte string
