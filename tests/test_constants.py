"""One source of truth for the dataset IDs, server roots, cache folder and voyage pattern (final review M7).

Each constant is defined once, in the module that uses it to fetch data. Every other place imports it, and this test fails when a
string literal that equals one of them appears anywhere else in the package (the way the Arctic sea ice tag went wrong)."""
import ast
import pathlib

import free_underway_data
from free_underway_data import cli, config, voyage
from free_underway_data.sinks import influx
from free_underway_data.sources import argo, bremen, coastwatch, copernicus, osmc

PACKAGE = pathlib.Path(free_underway_data.__file__).parent

CONSTANTS = {
    "bremen.SEA_ICE_DATASETS[antarctic]": bremen.SEA_ICE_DATASETS["antarctic"],
    "bremen.SEA_ICE_DATASETS[arctic]": bremen.SEA_ICE_DATASETS["arctic"],
    "bremen.BREMEN": bremen.BREMEN,
    "coastwatch.SST_DATASET": coastwatch.SST_DATASET,
    "coastwatch.CHL_DATASET": coastwatch.CHL_DATASET,
    "coastwatch.COASTWATCH": coastwatch.COASTWATCH,
    "coastwatch.CHL_SERVER": coastwatch.CHL_SERVER,
    "argo.ARGO_CORE_DATASET": argo.ARGO_CORE_DATASET,
    "argo.ARGO_BGC_DATASET": argo.ARGO_BGC_DATASET,
    "argo.IFREMER": argo.IFREMER,
    "osmc.OSMC_DATASET": osmc.OSMC_DATASET,
    "osmc.OSMC": osmc.OSMC,
    "copernicus.CURRENTS_DATASET": copernicus.CURRENTS_DATASET,
    "copernicus.WAVES_DATASET": copernicus.WAVES_DATASET,
    "copernicus.CHL_CMEMS_DATASET": copernicus.CHL_CMEMS_DATASET,
    "copernicus.SST_OSTIA_DATASET": copernicus.SST_OSTIA_DATASET,
    "config.DEFAULT_CACHE_DIR": config.DEFAULT_CACHE_DIR,
}


def string_literals(path):
    """(value, line) of every string constant in a module that is not a docstring."""
    tree = ast.parse(path.read_text())
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef)) and node.body and isinstance(node.body[0], ast.Expr) \
                and isinstance(node.body[0].value, ast.Constant):
            docstrings.add(id(node.body[0].value))
    return [(n.value, n.lineno) for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docstrings]


def test_every_constant_is_written_out_exactly_once_in_the_package():
    found = {name: [] for name in CONSTANTS}
    for path in sorted(PACKAGE.rglob("*.py")):
        for value, line in string_literals(path):
            for name, constant in CONSTANTS.items():
                if value.rstrip("/") == constant:          # a root written with its closing slash is the same literal
                    found[name].append(f"{path.relative_to(PACKAGE)}:{line}")
    assert {name: where for name, where in found.items() if len(where) != 1} == {}, found


def test_the_influx_datasets_are_the_constants_of_the_sources():
    spec = {p: s["const"]["dataset"] for p, s in influx.SPEC.items()}
    assert spec == {
        "sea_ice": bremen.SEA_ICE_DATASETS["antarctic"], "sst_mur": coastwatch.SST_DATASET,
        "sst_ostia": copernicus.SST_OSTIA_DATASET, "chlorophyll_noaa20": coastwatch.CHL_DATASET,
        "chlorophyll_copernicus": copernicus.CHL_CMEMS_DATASET, "currents_sea_level": copernicus.CURRENTS_DATASET,
        "waves": copernicus.WAVES_DATASET, "argo": argo.ARGO_CORE_DATASET, "argo_levels": argo.ARGO_CORE_DATASET,
        "argo_bgc": argo.ARGO_BGC_DATASET, "argo_bgc_levels": argo.ARGO_BGC_DATASET, "drifters": osmc.OSMC_DATASET}
    assert influx.ARCTIC_SEA_ICE_DATASET == bremen.SEA_ICE_DATASETS["arctic"]


def test_the_sea_ice_file_names_hold_the_dataset_id_of_their_grid():
    for hemisphere, dataset in bremen.SEA_ICE_DATASETS.items():
        stem, version = dataset.rsplit("-", 1)                       # asi-AMSR2-s3125 and v5.4
        assert bremen.HEMISPHERES[hemisphere]["url"].endswith(f"{stem}-{{ymd}}-{version}.tif")
        assert bremen.OWN_FILES[0] == "asi-AMSR2-*.tif" and dataset.startswith("asi-AMSR2-")


def test_check_probes_the_servers_the_data_comes_from():
    assert cli.SOURCE_URLS == {
        "sea_ice": bremen.BREMEN + "/", "sst_mur": coastwatch.COASTWATCH + "/", "chlorophyll_noaa20": coastwatch.CHL_SERVER + "/",
        "argo": argo.IFREMER + "/", "argo_bgc": argo.IFREMER + "/", "drifters": osmc.OSMC + "/"}
    assert bremen.HEMISPHERES["antarctic"]["url"].startswith(bremen.BREMEN + "/")
    assert bremen.HEMISPHERES["arctic"]["url"].startswith(bremen.BREMEN + "/")


def test_the_cache_folder_default_is_defined_once():
    import os
    assert config.DEFAULTS["cache_dir"] == config.DEFAULT_CACHE_DIR
    assert bremen.CACHE_DIR == os.path.expanduser(config.DEFAULT_CACHE_DIR)


def test_the_voyage_pattern_is_defined_once():
    assert voyage.VOYAGE_RE.pattern == r"[A-Za-z0-9_]+"
    assert [v for v, _ in string_literals(PACKAGE / "voyage.py") if v == voyage.VOYAGE_RE.pattern] == [voyage.VOYAGE_RE.pattern]


def test_docs_products_page_names_every_dataset_the_package_asks_for():
    text = (PACKAGE.parent.parent / "docs" / "products.md").read_text()
    ids = [v for k, v in CONSTANTS.items() if k.endswith("DATASET") or "SEA_ICE_DATASETS" in k]
    assert [i for i in ids if i not in text] == []
