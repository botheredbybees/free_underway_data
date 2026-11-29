"""A product has to be registered in several places that no import forces you to fill in. These checks fail, with the name of the
missing place, when a product (or a file family) is added to one list and forgotten in another. See docs/sops/add-a-source.md."""
from free_underway_data import cli, registry
from free_underway_data.config import PRODUCT_NAMES
from free_underway_data.sinks import influx, nc_specs

PROFILE_OR_DRIFTER_FILES = {"argo", "argo_bgc", "drifters"}      # built by build_profiles / build_drifters, not from TRAJECTORY_SPECS


def test_every_file_family_has_an_influx_description():
    missing = sorted(sub for sub in registry.FILES if sub not in influx.SPEC)
    assert not missing, f"sinks/influx.py SPEC has no entry for: {missing}"


def test_every_product_has_a_netcdf_description():
    missing = sorted(n for n in PRODUCT_NAMES if n not in nc_specs.TRAJECTORY_SPECS and n not in PROFILE_OR_DRIFTER_FILES)
    assert not missing, f"sinks/nc_specs.py TRAJECTORY_SPECS has no entry (and not a profile or drifter product): {missing}"


def test_the_netcdf_descriptions_name_only_known_products():
    unknown = sorted(set(nc_specs.TRAJECTORY_SPECS) - set(PRODUCT_NAMES))
    assert not unknown, f"nc_specs.TRAJECTORY_SPECS names products that do not exist: {unknown}"


def test_every_product_that_needs_no_account_is_probed_by_check():
    missing = sorted(n for n in PRODUCT_NAMES if n not in registry.NEEDS_ACCOUNT and n not in cli.SOURCE_URLS)
    assert not missing, f"cli.SOURCE_URLS has no server address for: {missing}"


def test_the_account_list_names_only_known_products():
    assert registry.NEEDS_ACCOUNT <= set(PRODUCT_NAMES)
