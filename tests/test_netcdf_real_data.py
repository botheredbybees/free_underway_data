"""NetCDF files built from REAL recorded data are checked against the CSVs they came from (the output is checked, not only the code that builds it).

The package runs over the recorded public answers in tests/golden/responses (MUR SST, VIIRS chlorophyll, Argo core, Argo
biogeochemical, surface drifters) with no network and no legacy script, into a temporary voyage tree, so the CSVs hold real
values. Every file is built with build_all and read back raw (auto-masking off): the out-of-range scan must be empty, every
CSV number must be in the file unchanged, the ragged-array bookkeeping must add up and the CF checker must find nothing.
Run with -s to see the minimum, maximum and count of every variable."""
import csv
import datetime as dt
import glob
import json
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import netCDF4
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))      # golden/ is a plain directory of helpers

from free_underway_data import registry, runner
from free_underway_data.errors import ProductError
from free_underway_data.position import make_position_reader
from free_underway_data.sinks import nc_specs, netcdf
from free_underway_data.sources import argo

from golden import fixtures as fx
from test_netcdf_cf import checker
from test_netcdf_commands import make_cfg

META = json.loads((fx.RESPONSES / "meta.json").read_text())
NOW = fx.parse_now(META["now"])
FOLDER = "satellite_and_argo_data"
PRODUCTS = ["sst_mur", "chlorophyll_noaa20", "argo", "argo_bgc", "drifters"]
EPOCH = dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc)

pytestmark = pytest.mark.skipif(not (fx.RESPONSES / "index.json").exists(), reason="no recorded responses (tests/golden/responses/index.json)")


@pytest.fixture(scope="module")
def real(tmp_path_factory):
    """Run the five products over the recordings once; the voyage tree, its config and the NetCDF files built from it."""
    root = tmp_path_factory.mktemp("real_data")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(argo, "ARGO_MAX_NEW_PER_RUN", META["max_new_argo"])
        mp.setattr(argo, "ARGO_BGC_MAX_NEW_PER_RUN", META["max_new_argo_bgc"])
        fx.write_position_csv(root / fx.VOYAGE, NOW, *META["positions"][0])
        results = runner.run(NOW, fx.VOYAGE, str(root), PRODUCTS, {}, cache_dir=str(root / "cache"), net=fx.RecordedNet(ProductError),
                             position=make_position_reader(fx.POSITION_CONFIG))
    assert all(v.startswith("ok:") for v in results.values()), results
    cfg = make_cfg(root)
    paths = netcdf.build_all(cfg, fx.VOYAGE, PRODUCTS, NOW)
    return {"root": root, "cfg": cfg, "folder": root / fx.VOYAGE / FOLDER, "paths": paths, "results": results}


# --- reading the CSVs on our own (not through the builder) ------------------------------------------------------------------

def csv_rows(folder, product):
    subdir, prefix = registry.FILES[product]
    rows = []
    for path in sorted(glob.glob(os.path.join(folder, subdir, f"{prefix}_*.csv"))):
        with open(path, newline="") as f:
            rows.extend(csv.DictReader(f))
    return rows


def first_of_each(rows):
    seen, out = set(), []
    for r in rows:
        ident = tuple(sorted(r.items()))
        if ident not in seen:
            seen.add(ident)
            out.append(r)
    return out


def number(text):
    text = (text or "").strip()
    return float(text) if text else math.nan


def seconds(text):
    text = (text or "").strip()
    if not text:
        return math.nan
    if len(text) == 10:
        text += "T00:00:00Z"
    return (dt.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc) - EPOCH).total_seconds()


def flag(text):
    text = (text or "").strip()
    return float(int(text)) if text else -1.0


KINDS = {"f": number, "t": seconds, "q": flag}


def compare(problems, label, ds, var, texts, kind):
    """The variable's raw values must be the CSV values: numbers exactly (f8), an empty field NaN (or -1 for a flag)."""
    got = np.asarray(ds[var][:], dtype="f8")
    want = np.array([KINDS[kind](t) for t in texts], dtype="f8")
    if got.shape != want.shape:
        problems.append(f"{label} {var}: {got.shape[0]} values in the file, {want.shape[0]} in the CSV")
        return
    same = (got == want) | (np.isnan(got) & np.isnan(want))
    if not same.all():
        i = int(np.argmin(same))
        problems.append(f"{label} {var}: {int((~same).sum())} value(s) differ, first at {i}: file {got[i]!r}, CSV {texts[i]!r}")


def check_trajectory(problems, ds, folder, product):
    rows = sorted(csv_rows(folder, product), key=lambda r: r["ship_time_utc"])
    if ds.dimensions["obs"].size != len(rows):
        problems.append(f"{product}: obs is {ds.dimensions['obs'].size}, the CSV has {len(rows)} rows")
    compare(problems, product, ds, "time", [r["ship_time_utc"] for r in rows], "t")
    compare(problems, product, ds, "latitude", [r["ship_latitude"] for r in rows], "f")
    compare(problems, product, ds, "longitude", [r["ship_longitude"] for r in rows], "f")
    compare(problems, product, ds, "product_age_days", [r["product_age_days"] for r in rows], "f")
    for col, name, *_ in nc_specs.TRAJECTORY_SPECS[product]["vars"]:
        compare(problems, product, ds, name, [r[col] for r in rows], "f")


def ids(ds, var):
    return [s.strip() for s in netCDF4.chartostring(ds[var][:])]


def check_profiles(problems, ds, folder, product):
    profile_rows = csv_rows(folder, product)
    level_rows = first_of_each(csv_rows(folder, product + "_levels"))
    first = {}
    for r in profile_rows:
        first.setdefault((r["platform_number"].strip(), r["cycle_number"].strip()), r)
    by = {}
    for r in level_rows:
        k = (r["platform_number"].strip(), r["cycle_number"].strip())
        if k not in first:
            problems.append(f"{product}: a level row of {k} has no profile row")
        by.setdefault(k, []).append(r)
    file_ids = ids(ds, "profile_id")
    keys = [tuple(i.split(":")) for i in file_ids]
    if sorted(keys) != sorted(first):
        problems.append(f"{product}: the profiles in the file are not the profiles in the CSV")
        return
    ordered = [first[k] for k in keys]
    levels = [lv for k in keys for lv in by.get(k, [])]
    sizes = np.asarray(ds["row_size"][:])
    if list(sizes) != [len(by.get(k, [])) for k in keys]:
        problems.append(f"{product}: row_size does not match the levels of each profile")
    if int(sizes.sum()) != ds.dimensions["obs"].size or ds.dimensions["obs"].size != len(levels):
        problems.append(f"{product}: row_size sums to {int(sizes.sum())}, obs is {ds.dimensions['obs'].size}, the CSV has {len(levels)} levels")
    if ds.dimensions["profile"].size != len(first):
        problems.append(f"{product}: {ds.dimensions['profile'].size} profiles in the file, {len(first)} distinct (platform, cycle) in the CSV")
    compare(problems, product, ds, "time", [p["profile_time_utc"] for p in ordered], "t")
    compare(problems, product, ds, "latitude", [p["profile_latitude"] for p in ordered], "f")
    compare(problems, product, ds, "longitude", [p["profile_longitude"] for p in ordered], "f")
    for col, name, *_ in nc_specs.PROFILE_FLOAT_VARS:
        compare(problems, product, ds, name, [p[col] for p in ordered], "f")
    for col, name, _ in nc_specs.PROFILE_TIME_VARS:
        compare(problems, product, ds, name, [p[col] for p in ordered], "t")
    for col, name, _dtype, _u, _l, _s, _lo, _hi, qc in nc_specs.PROFILE_LEVEL_VARS[product]:
        compare(problems, product, ds, name, [lv[col] for lv in levels], "f")
        if qc:
            compare(problems, product, ds, qc, [lv[qc] for lv in levels], "q")
        if col in profile_rows[0]:
            compare(problems, product, ds, f"shallowest_{name}", [p[col] for p in ordered], "f")
            if qc and qc in profile_rows[0]:
                compare(problems, product, ds, f"shallowest_{qc}", [p[qc] for p in ordered], "q")


def check_drifters(problems, ds, folder, product="drifters"):
    rows = first_of_each(csv_rows(folder, product))
    codes = sorted({r["platform_code"].strip() for r in rows})
    if ids(ds, "trajectory_id") != codes:
        problems.append("drifters: the buoys in the file are not the buoys in the CSV")
        return
    obs = []
    for c in codes:
        obs.extend(sorted((r for r in rows if r["platform_code"].strip() == c), key=lambda r: seconds(r["obs_time_utc"])))
    sizes = np.asarray(ds["row_size"][:])
    if int(sizes.sum()) != ds.dimensions["obs"].size or ds.dimensions["obs"].size != len(obs):
        problems.append(f"drifters: row_size sums to {int(sizes.sum())}, obs is {ds.dimensions['obs'].size}, the CSV has {len(obs)} rows")
    if ds.dimensions["trajectory"].size != len(codes):
        problems.append(f"drifters: {ds.dimensions['trajectory'].size} trajectories in the file, {len(codes)} buoys in the CSV")
    compare(problems, product, ds, "time", [r["obs_time_utc"] for r in obs], "t")
    compare(problems, product, ds, "latitude", [r["latitude"] for r in obs], "f")
    compare(problems, product, ds, "longitude", [r["longitude"] for r in obs], "f")
    for col, name, *_ in nc_specs.DRIFTER_VARS:
        compare(problems, product, ds, name, [r[col] for r in obs], "f")
    for col, name, _ in nc_specs.DRIFTER_TIME_VARS:
        compare(problems, product, ds, name, [r[col] for r in obs], "t")


def product_of(path):
    return os.path.basename(path).rsplit("_", 1)[0]


def readback_problems(folder, paths):
    """Differences between each NetCDF file (read raw) and the CSVs it was built from; [] when every number matches."""
    problems = []
    for path in paths:
        product = product_of(path)
        with netCDF4.Dataset(path) as ds:
            ds.set_auto_mask(False)
            if product in nc_specs.TRAJECTORY_SPECS:
                check_trajectory(problems, ds, folder, product)
            elif product in nc_specs.PROFILE_LEVEL_VARS:
                check_profiles(problems, ds, folder, product)
            else:
                check_drifters(problems, ds, folder)
    return problems


def range_problems(paths):
    return [f"{os.path.basename(p)}: {m}" for p in paths for m in netcdf.warn_out_of_range(p)]


def variable_stats(path):
    """(name, minimum, maximum, count) of every numeric variable, raw, leaving out NaN and the integer fill value."""
    out = []
    with netCDF4.Dataset(path) as ds:
        ds.set_auto_mask(False)
        for name, v in ds.variables.items():
            if v.dtype.kind not in "fi" or v.ndim == 0:
                continue
            a = np.asarray(v[:], dtype="f8")
            a = a[np.isfinite(a)]
            if v.dtype.kind == "i" and hasattr(v, "_FillValue"):
                a = a[a != float(v._FillValue)]
            out.append((name, a.min() if a.size else math.nan, a.max() if a.size else math.nan, int(a.size)))
    return out


# --- the tests --------------------------------------------------------------------------------------------------------------

def test_the_recorded_run_wrote_all_five_files_with_observations(real):
    assert sorted(product_of(p) for p in real["paths"]) == sorted(PRODUCTS)
    for path in real["paths"]:
        with netCDF4.Dataset(path) as ds:
            assert ds.dimensions["obs"].size >= 1, path
    for product in PRODUCTS:
        assert csv_rows(real["folder"], product), f"no real {product} CSV rows"
    assert csv_rows(real["folder"], "argo_levels") and csv_rows(real["folder"], "argo_bgc_levels")


def test_no_real_value_is_outside_its_valid_range(real):
    assert range_problems(real["paths"]) == []


def test_every_csv_number_reads_back_identical_and_every_empty_field_is_missing(real):
    assert readback_problems(real["folder"], real["paths"]) == []


def test_the_cf_checker_finds_no_errors_or_warnings_on_every_file(real):
    exe = checker()
    for path in real["paths"]:
        r = subprocess.run([exe, "-v", "1.8", path], capture_output=True, text=True)
        text = r.stdout + r.stderr
        errors = re.search(r"ERRORS detected:\s*(\d+)", text)
        warnings = re.search(r"WARNINGS given:\s*(\d+)", text)
        assert errors and warnings, f"{path}: no summary in the checker output:\n{text[-2000:]}"
        assert (int(errors.group(1)), int(warnings.group(1))) == (0, 0), f"{path}\n{text}"


def test_print_minimum_maximum_and_count_of_every_variable(real, capsys):
    with capsys.disabled():
        for path in real["paths"]:
            print(f"\n{os.path.basename(path)}")
            for name, lo, hi, n in variable_stats(path):
                print(f"  {name:36s} min {lo:>16.6g}  max {hi:>16.6g}  n {n}")
    for path in real["paths"]:
        assert any(n > 0 for *_, n in variable_stats(path))


def test_a_corrupted_real_value_makes_the_validation_fail(real, tmp_path):
    """The check can fail: a copy of the real tree with one salinity of 99 (valid_max 50) under flag 1 is reported."""
    tree = tmp_path / "copy" / fx.VOYAGE / FOLDER
    shutil.copytree(real["folder"], tree)
    levels_csv = sorted(glob.glob(str(tree / "argo" / "argo_profile_levels_nearby_*.csv")))[0]
    with open(levels_csv, newline="") as f:
        rows = list(csv.DictReader(f))
        columns = list(rows[0])
    victim = next(r for r in rows if r["psal_psu"].strip())
    victim["psal_psu"], victim["psal_qc"] = "99.0", "1"
    with open(levels_csv, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns)
        w.writeheader()
        w.writerows(rows)
    cfg = make_cfg(tmp_path / "copy")
    paths = netcdf.build_all(cfg, fx.VOYAGE, PRODUCTS, NOW)
    assert any(p.endswith("argo_GOLD01.nc") for p in paths)
    found = range_problems(paths)
    assert any("argo_GOLD01.nc: psal: " in m for m in found), found
    assert readback_problems(tree, paths) == []             # the value itself is in the file, unchanged
    victim["psal_qc"] = "4"                                 # the same value flagged bad is the data's own statement: not reported
    with open(levels_csv, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns)
        w.writeheader()
        w.writerows(rows)
    assert not any("argo_GOLD01.nc: psal: " in m for m in range_problems(netcdf.build_all(cfg, fx.VOYAGE, PRODUCTS, NOW)))


def test_the_readback_check_can_fail(real, tmp_path):
    """A copy of one real file with one value changed is reported (so the equality check is not vacuous)."""
    copy = tmp_path / "sst_mur_GOLD01.nc"
    shutil.copy(next(p for p in real["paths"] if product_of(p) == "sst_mur"), copy)
    with netCDF4.Dataset(copy, "a") as ds:
        ds.set_auto_mask(False)
        ds["sst"][0] = ds["sst"][0] + 1e-9 if np.isfinite(ds["sst"][0]) else 1.0
    found = readback_problems(real["folder"], [str(copy)])
    assert any("sst:" in m for m in found), found
