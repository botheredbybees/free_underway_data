"""Build one tiny file per position-sampled product and run the CF checker on it: 0 errors and 0 warnings."""
import csv
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from free_underway_data import registry
from free_underway_data.sinks import netcdf, nc_specs
from free_underway_data.sources import bremen, coastwatch, copernicus

COLUMNS = {
    "sea_ice": bremen.SEA_ICE_COLUMNS,
    "sst_mur": coastwatch.SST_COLUMNS,
    "chlorophyll_noaa20": coastwatch.CHL_COLUMNS,
    "currents_sea_level": copernicus.CURRENTS_COLUMNS,
    "waves": copernicus.WAVES_COLUMNS,
    "chlorophyll_copernicus": copernicus.CHL_CMEMS_COLUMNS,
    "sst_ostia": copernicus.SST_OSTIA_COLUMNS,
}
CHECKER = Path(__file__).resolve().parent.parent / ".venv" / "bin" / "cfchecks"


def checker():
    exe = shutil.which("cfchecks") or (str(CHECKER) if CHECKER.exists() else None)
    if not exe:
        pytest.skip("the CF checker is not installed (pip install free_underway_data[cf])")
    return exe


def make_rows(product):
    """Three rows; the first two share a ship time (the position source can lag), the third has empty values."""
    cols = COLUMNS[product]
    times = ["2026-11-27T19:58:00Z", "2026-11-27T19:58:00Z", "2026-11-27T22:58:00Z"]
    rows = []
    for i, t in enumerate(times):
        row = {}
        for c in cols:
            if c == "run_time_utc":
                row[c] = t
            elif c == "ship_time_utc":
                row[c] = t
            elif c == "ship_latitude":
                row[c] = f"{-60.5 - 0.1 * i}"
            elif c == "ship_longitude":
                row[c] = f"{140.25 + 0.05 * i}"
            elif c == "product_valid_date":
                row[c] = "2026-11-26"
            elif c == "product_valid_time_utc":
                row[c] = "2026-11-26T09:00:00Z"
            elif c == "product_age_days":
                row[c] = "1.46"
            elif c == "source":
                row[c] = "TEST"
            elif i == 2 and c != "box_cells":
                row[c] = ""
            else:
                row[c] = "0.5"
        rows.append(row)
    return rows


def write_csv(folder, product, rows):
    subdir, prefix = registry.FILES[product]
    d = Path(folder) / subdir
    d.mkdir(parents=True, exist_ok=True)
    with open(d / f"{prefix}_2026-11-27.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS[product])
        w.writeheader()
        w.writerows(rows)


def test_every_trajectory_product_has_columns_in_this_test():
    assert set(COLUMNS) == set(nc_specs.TRAJECTORY_SPECS)


@pytest.mark.parametrize("product", sorted(COLUMNS))
def test_cf_checker_finds_no_errors_or_warnings(tmp_path, product):
    exe = checker()
    folder = tmp_path / "satellite_and_argo_data"
    write_csv(folder, product, make_rows(product))
    out = netcdf.build_product(str(folder), "TEST01", product, {"institution": "I", "creator_name": "C", "platform": "P"})
    r = subprocess.run([exe, "-v", "1.8", out], capture_output=True, text=True)
    text = r.stdout + r.stderr
    errors = re.search(r"ERRORS detected:\s*(\d+)", text)
    warnings = re.search(r"WARNINGS given:\s*(\d+)", text)
    assert errors and warnings, f"no summary in the checker output:\n{text[-2000:]}"
    assert (int(errors.group(1)), int(warnings.group(1))) == (0, 0), text


def test_two_rows_sharing_a_ship_time_are_kept_and_the_file_passes(tmp_path):
    exe = checker()
    folder = tmp_path / "satellite_and_argo_data"
    rows = make_rows("sst_ostia")
    assert rows[0]["ship_time_utc"] == rows[1]["ship_time_utc"]
    write_csv(folder, "sst_ostia", rows)
    out = netcdf.build_product(str(folder), "TEST01", "sst_ostia", {})
    import netCDF4
    with netCDF4.Dataset(out) as ds:
        assert ds.dimensions["obs"].size == 3
        assert ds["time"][0] == ds["time"][1]
    text = subprocess.run([exe, "-v", "1.8", out], capture_output=True, text=True).stdout
    assert "ERRORS detected: 0" in text and "WARNINGS given: 0" in text, text


@pytest.mark.parametrize("product", ["argo", "argo_bgc", "drifters"])
def test_cf_checker_on_argo_and_drifter_files(tmp_path, product):
    """Core Argo with a profile that has no levels, biogeochemical Argo, and drifters: 0 errors and 0 warnings."""
    from test_netcdf_profiles import write_bgc, write_core, write_drifters
    exe = checker()
    folder = tmp_path / "satellite_and_argo_data"
    {"argo": lambda f: write_core(f, with_empty=True, orphans=1), "argo_bgc": write_bgc, "drifters": write_drifters}[product](folder)
    out = netcdf.build_product(str(folder), "TEST01", product, {"institution": "I", "creator_name": "C", "platform": "P"})
    text = subprocess.run([exe, "-v", "1.8", out], capture_output=True, text=True)
    text = text.stdout + text.stderr
    errors = re.search(r"ERRORS detected:\s*(\d+)", text)
    warnings = re.search(r"WARNINGS given:\s*(\d+)", text)
    assert errors and warnings, f"no summary in the checker output:\n{text[-2000:]}"
    assert (int(errors.group(1)), int(warnings.group(1))) == (0, 0), text
