"""The package writes the legacy job's CSV files, InfluxDB lines and state byte for byte.

Runs against the frozen copy of the script in tests/golden/legacy (LEGACY_SIDECAR_DIR can name another directory holding
satellite_and_argo_sidecars.py). This test is the gate for ever
moving a ship's job from the legacy script to the package. Recorded server answers and a fixed `now` and position (responses/meta.json) go to
both implementations; sea ice uses a synthetic grid and the Copernicus products a fake dataset (see fixtures.py).

TWO DOCUMENTED DIVERGENCES. (1) (2026-11-29, final review I7): the VIIRS chlorophyll dataset moved, the legacy script still asks the old
address (nesdisVHNnoaa20chlaDaily on coastwatch.pfeg.noaa.gov, which redirects) and the package asks the new one (noaacwN20VIIRSchlaDaily
on coastwatch.noaa.gov). So, and only so: RecordedNet answers the new address from the old address's recorded answer, and run_package
puts the package's `source` column of the chlorophyll_noaa20 CSV rows, the `dataset` tag of its Influx points and the asked chlorophyll URL
into the legacy wording before the comparison (fixtures.legacy_*). The raw package output is kept in "raw_tree" and checked to carry the
(2) (2026-12-04) the package adds the field `lag_from_ship_hours` to the Argo, Argo BGC and drifter InfluxDB points (fixtures.legacy_lines takes it
out before the comparison). Every other byte must be identical."""
import json
import os
import shutil
import sys

import pytest

LEGACY = os.environ.get("LEGACY_SIDECAR_DIR") or os.path.join(os.path.dirname(__file__), "legacy")

from free_underway_data import registry, runner  # noqa: E402
from free_underway_data.errors import ProductError as PackageProductError  # noqa: E402
from free_underway_data.position import make_position_reader  # noqa: E402
from free_underway_data.sinks import influx as package_influx  # noqa: E402
from free_underway_data.sources import argo as package_argo, copernicus as package_copernicus  # noqa: E402

from . import fixtures as fx  # noqa: E402

META = json.loads((fx.RESPONSES / "meta.json").read_text())
NOW = fx.parse_now(META["now"])
POSITIONS = [tuple(p) for p in META["positions"]]
FOLDER = "satellite_and_argo_data"
# Each of these must exist in both trees with at least one data row (Step 0 item 3).
REQUIRED_FILES = ["bremen_amsr2/sea_ice/sea_ice_", "noaa_coastwatch/sst_mur/sst_mur_",
                  "noaa_coastwatch/chlorophyll_noaa20/chlorophyll_noaa20_", "argo/argo_profiles_nearby_",
                  "argo/argo_profile_levels_nearby_", "argo/argo_bgc_profiles_nearby_", "argo/argo_bgc_profile_levels_nearby_",
                  "noaa_osmc/drifters/drifters_nearby_", "copernicus_marine/sst_ostia/sst_ostia_",
                  "copernicus_marine/chlorophyll_copernicus/chlorophyll_copernicus_",
                  "copernicus_marine/currents_sea_level/currents_sea_level_", "copernicus_marine/waves/waves_"]


class StubWriter:
    """An InfluxDB writer that keeps what it is given."""

    def __init__(self):
        self.lines = []

    def write(self, lines):
        self.lines.extend(lines)
        return len(lines)


def csv_tree(folder):
    return {str(p.relative_to(folder)): p.read_bytes() for p in sorted(folder.rglob("*.csv"))}


def all_files(folder):
    return sorted(str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file())


def diff_trees(a, b):
    """Differences between two {path: bytes} trees, each as a readable line (empty list = identical)."""
    out = [f"only in the first: {p}" for p in sorted(set(a) - set(b))]
    out += [f"only in the second: {p}" for p in sorted(set(b) - set(a))]
    for p in sorted(set(a) & set(b)):
        if a[p] != b[p]:
            la, lb = a[p].decode().splitlines(), b[p].decode().splitlines()
            n = next((i for i, (x, y) in enumerate(zip(la, lb)) if x != y), min(len(la), len(lb)))
            out.append(f"{p}: first difference at line {n + 1}: {la[n] if n < len(la) else '<end>'!r} vs {lb[n] if n < len(lb) else '<end>'!r}")
    return out


def strip_seconds(value):
    """A state with every `seconds` (timing) entry removed, recursively."""
    if isinstance(value, dict):
        return {k: strip_seconds(v) for k, v in value.items() if k != "seconds"}
    if isinstance(value, list):
        return [strip_seconds(v) for v in value]
    return value


def data_rows(blob):
    return max(len(blob.decode().splitlines()) - 1, 0)


def run_legacy(legacy, out_root, cache, mp, repeat=1):
    """Run the legacy job `repeat` times in a row on one tree and one state; "runs" holds the CSVs and Influx lines of each pass."""
    fx.patch_both(mp, legacy, package_argo, package_copernicus, NOW)
    fx.write_bremen(cache, NOW, POSITIONS)
    net, state = fx.RecordedNet(legacy.ProductError), {}
    folder = out_root / fx.VOYAGE / FOLDER
    runs = []
    for _ in range(repeat):
        influx = StubWriter()
        for lat, lon in POSITIONS:
            fx.write_position_csv(out_root / fx.VOYAGE, NOW, lat, lon)
            legacy.run(NOW, fx.VOYAGE, str(out_root), fx.PRODUCT_ORDER, state, cache_dir=str(cache), net=net, influx=influx)
        runs.append({"tree": csv_tree(folder), "influx": influx.lines})
    return {"folder": folder, "tree": csv_tree(folder), "files": all_files(folder), "influx": influx.lines, "state": state,
            "backfill": legacy.sinflux.backfill_lines(str(folder), fx.VOYAGE, legacy.FILES), "requested": net.requested,
            "runs": runs}


def run_package(out_root, cache, mp, legacy, repeat=1):
    fx.patch_both(mp, legacy, package_argo, package_copernicus, NOW)
    fx.write_bremen(cache, NOW, POSITIONS)
    net, state = fx.RecordedNet(PackageProductError), {}
    position = make_position_reader(fx.POSITION_CONFIG)
    folder = out_root / fx.VOYAGE / FOLDER
    runs = []
    for _ in range(repeat):
        influx = StubWriter()
        for lat, lon in POSITIONS:
            fx.write_position_csv(out_root / fx.VOYAGE, NOW, lat, lon)
            runner.run(NOW, fx.VOYAGE, str(out_root), fx.PRODUCT_ORDER, state, cache_dir=str(cache), net=net, position=position,
                       influx=influx)
        runs.append({"tree": fx.legacy_chlorophyll_tree(csv_tree(folder)), "influx": fx.legacy_lines(influx.lines)})
    raw = csv_tree(folder)
    return {"folder": folder, "tree": fx.legacy_chlorophyll_tree(raw), "raw_tree": raw, "files": all_files(folder),
            "influx": fx.legacy_lines(influx.lines), "raw_influx": influx.lines, "state": state,
            "backfill": fx.legacy_lines(package_influx.backfill_lines(str(folder), fx.VOYAGE, registry.FILES)),
            "requested": [fx.legacy_url(u) for u in net.requested], "raw_requested": net.requested, "runs": runs}


@pytest.fixture(scope="module")
def legacy():
    return fx.load_legacy(LEGACY)


@pytest.fixture(scope="module")
def both(legacy, tmp_path_factory):
    root = tmp_path_factory.mktemp("golden")
    with pytest.MonkeyPatch.context() as mp:
        leg = run_legacy(legacy, root / "legacy_out", root / "legacy_cache", mp)
    with pytest.MonkeyPatch.context() as mp:
        pkg = run_package(root / "package_out", root / "package_cache", mp, legacy)
    return leg, pkg


def test_package_writes_the_same_csvs_as_the_legacy_script(both):
    leg, pkg = both
    assert leg["tree"], "the comparison must not pass on two empty trees"
    assert diff_trees(leg["tree"], pkg["tree"]) == []
    assert leg["tree"] == pkg["tree"]
    assert leg["files"] == pkg["files"]               # the same files, README.txt included (its text differs on purpose)


def test_both_trees_hold_every_product_with_at_least_one_row(both):
    for name, side in zip(("legacy", "package"), both):
        for prefix in REQUIRED_FILES:
            blobs = [b for path, b in side["tree"].items() if path.startswith(prefix)]
            assert blobs, f"{name}: no file {prefix}*.csv"
            assert sum(data_rows(b) for b in blobs) >= 1, f"{name}: {prefix}*.csv has no data row"


def test_the_sea_ice_row_has_real_values(both):
    # The synthetic grid puts the ship in noisy ice: a concentration, a 3x3 mean and a distance to the edge must all be written.
    for side in both:
        [blob] = [b for p, b in side["tree"].items() if p.startswith("bremen_amsr2/sea_ice/")]
        header, *rows = [line.split(",") for line in blob.decode().splitlines()]
        for row in rows:
            r = dict(zip(header, row))
            assert r["sea_ice_concentration_pct"] and r["sea_ice_concentration_3x3_mean_pct"] and r["ice_edge_distance_km"]


def test_the_chlorophyll_divergence_is_real_and_limited_to_the_dataset_names(both):
    leg, pkg = both
    [path] = [p for p in leg["tree"] if p.startswith(fx.CHL_DIR)]
    assert fx.OLD_CHL_SOURCE.encode() in leg["tree"][path] and fx.NEW_CHL_SOURCE.encode() not in leg["tree"][path]
    assert fx.NEW_CHL_SOURCE.encode() in pkg["raw_tree"][path] and fx.OLD_CHL_SOURCE.encode() not in pkg["raw_tree"][path]
    assert any(u.startswith(fx.NEW_CHL) for u in pkg["raw_requested"]) and any(u.startswith(fx.OLD_CHL) for u in leg["requested"])
    assert any(l.startswith("chlorophyll_noaa20,") and ",dataset=noaacwN20VIIRSchlaDaily" in l for l in pkg["raw_influx"])
    # the normalisation touches nothing but those names: undo it by hand and the raw package output is recovered exactly
    undone = pkg["raw_tree"][path].decode().replace(fx.NEW_CHL_SOURCE, fx.OLD_CHL_SOURCE).encode()
    assert undone == leg["tree"][path]
    assert {p: b for p, b in pkg["raw_tree"].items() if p != path} == {p: b for p, b in leg["tree"].items() if p != path}
    # and it cannot hide a different change: only the source column of that product's rows is rewritten
    tampered = {path: pkg["raw_tree"][path].replace(b"NOAA CoastWatch ERDDAP", b"NOAA CoastWatch ERDDAx", 1),
                "other/x.csv": ("a," + fx.NEW_CHL_SOURCE + "\n").encode()}
    assert fx.legacy_chlorophyll_tree(tampered)["other/x.csv"] == tampered["other/x.csv"]
    assert fx.legacy_chlorophyll_tree(tampered)[path] != leg["tree"][path]


def test_the_lag_field_is_real_and_limited_to_the_argo_and_drifter_points(both):
    leg, pkg = both
    lagged = [l for l in pkg["raw_influx"] if ",lag_from_ship_hours=" in l]
    assert lagged and {l.split(",", 1)[0] for l in lagged} <= {"argo_profiles", "argo_bgc_profiles", "drifters"}
    assert {l.split(",", 1)[0] for l in lagged} == {"argo_profiles", "argo_bgc_profiles", "drifters"}
    assert not any(",lag_from_ship_hours=" in l for l in leg["influx"])
    # taking the field out recovers the legacy lines exactly, so nothing else differs; and no other measurement has it
    assert fx.legacy_lines(pkg["raw_influx"]) == leg["influx"]
    assert not any(",lag_from_ship_hours=" in l for l in pkg["raw_influx"] if l.split(",", 1)[0] not in
                   {"argo_profiles", "argo_bgc_profiles", "drifters"})


def test_each_run_asked_for_the_same_urls(both):
    leg, pkg = both
    assert leg["requested"] and leg["requested"] == pkg["requested"]


def test_influx_lines_are_identical(both):
    leg, pkg = both
    assert leg["influx"], "the comparison must not pass on two empty line lists"
    assert leg["influx"] == pkg["influx"]


def test_backfill_lines_are_identical(both):
    leg, pkg = both
    assert leg["backfill"], "the comparison must not pass on two empty line lists"
    assert leg["backfill"] == pkg["backfill"]


def test_final_state_is_identical_without_timings(both):
    leg, pkg = both
    assert leg["state"]["status"], "the state must hold the product statuses"
    assert strip_seconds(leg["state"]) == strip_seconds(pkg["state"])


# --- the comparison can fail ------------------------------------------------------------------------------------------------

def test_the_comparison_can_fail(both, legacy, tmp_path, monkeypatch):
    leg, pkg = both
    # 1. one character changed in a copy of one package output file is reported, and named
    copy = tmp_path / "copy"
    shutil.copytree(pkg["folder"], copy)
    victim = sorted(copy.rglob("sst_mur_*.csv"))[0]
    text = victim.read_bytes()
    i = text.index(b"NOAA")
    victim.write_bytes(text[:i] + b"n" + text[i + 1:])
    found = diff_trees(leg["tree"], fx.legacy_chlorophyll_tree(csv_tree(copy)))
    assert len(found) == 1 and "sst_mur" in found[0] and "first difference at line 2" in found[0]
    # a missing file is reported too
    victim.unlink()
    assert any("only in the first" in d and "sst_mur" in d for d in diff_trees(leg["tree"], fx.legacy_chlorophyll_tree(csv_tree(copy))))

    # 2. the package run with a different number formatter writes different files (every module that bound `fnum` is patched)
    patched = 0
    import free_underway_data.util as util
    real = util.fnum
    for name, mod in list(sys.modules.items()):
        if name.startswith("free_underway_data") and getattr(mod, "fnum", None) is real:
            monkeypatch.setattr(mod, "fnum", lambda v, digits=4: real(v, max(digits - 1, 0)))
            patched += 1
    assert patched >= 4
    mutated = run_package(tmp_path / "mut_out", tmp_path / "mut_cache", monkeypatch, legacy)
    found = diff_trees(leg["tree"], mutated["tree"])
    assert found and not any(d.startswith("only in") for d in found), found    # the same files, with different content


def test_the_influx_and_state_comparisons_can_fail(both, legacy, tmp_path, monkeypatch):
    leg, _ = both
    real = package_influx.line_for_row

    def altered(*a, **k):
        line = real(*a, **k)
        return line and line + " 0"
    monkeypatch.setattr(package_influx, "line_for_row", altered)
    mutated = run_package(tmp_path / "mut_out", tmp_path / "mut_cache", monkeypatch, legacy)
    assert mutated["influx"] != leg["influx"]
    assert mutated["backfill"] != leg["backfill"]
    assert diff_trees(leg["tree"], mutated["tree"]) == []           # only the influx output was changed
    # strip_seconds drops timings and nothing else
    a = {"status": {"x": {"seconds": 1.2, "error": None}}, "n": [1]}
    assert strip_seconds(a) == {"status": {"x": {"error": None}}, "n": [1]}
    assert strip_seconds({"status": {"x": {"seconds": 9, "error": "boom"}}}) != strip_seconds({"status": {"x": {"seconds": 9, "error": None}}})


def rows_by_file(tree):
    return {path: data_rows(blob) for path, blob in tree.items()}


def test_a_second_run_behaves_the_same_as_legacy(legacy, tmp_path):
    """Both implementations twice in a row on one tree and one state: the stateless products append a second row, Argo and the
    drifters (listed once) must not gain any, and the CSVs, both runs' Influx lines and the final state still agree."""
    with pytest.MonkeyPatch.context() as mp:
        leg = run_legacy(legacy, tmp_path / "legacy_out", tmp_path / "legacy_cache", mp, repeat=2)
    with pytest.MonkeyPatch.context() as mp:
        pkg = run_package(tmp_path / "package_out", tmp_path / "package_cache", mp, legacy, repeat=2)
    first, second = rows_by_file(leg["runs"][0]["tree"]), rows_by_file(leg["runs"][1]["tree"])
    for prefix in ("argo/argo_profiles_nearby_", "argo/argo_profile_levels_nearby_", "argo/argo_bgc_profiles_nearby_",
                   "argo/argo_bgc_profile_levels_nearby_", "noaa_osmc/drifters/drifters_nearby_"):
        [path] = [p for p in first if p.startswith(prefix)] or pytest.fail(f"legacy wrote no {prefix}*.csv in run 1")
        assert first[path] >= 1, f"legacy run 1 wrote no data row to {path}"
        assert second[path] == first[path], f"{path} gained rows in the second legacy run: listed-once path not exercised"
    [sea_ice] = [p for p in first if p.startswith("bremen_amsr2/sea_ice/")]
    assert second[sea_ice] > first[sea_ice], "the second legacy run added no sea_ice row: append path not exercised"
    # the package against the legacy script, run 1 and run 2 separately, then the end state
    for n in (0, 1):
        assert diff_trees(leg["runs"][n]["tree"], pkg["runs"][n]["tree"]) == [], f"run {n + 1}"
        assert leg["runs"][n]["influx"] and leg["runs"][n]["influx"] == pkg["runs"][n]["influx"], f"influx lines of run {n + 1}"
    assert rows_by_file(pkg["runs"][1]["tree"]) == second
    assert leg["tree"] == pkg["tree"]
    assert strip_seconds(leg["state"]) == strip_seconds(pkg["state"])


def test_an_unrecorded_url_is_an_error_not_an_empty_answer(legacy):
    for cls in (legacy.ProductError, PackageProductError):
        with pytest.raises(cls, match="no recorded response"):
            fx.RecordedNet(cls).get("https://example.invalid/not-recorded")
