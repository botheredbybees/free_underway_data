import datetime as dt
from pathlib import Path

from free_underway_data import registry
from free_underway_data.registry import DOCS, readme_text
from free_underway_data.writer import append_row, day_file, write_readme

UTC = dt.timezone.utc


NOW = dt.datetime(2026, 11, 27, 19, 45, tzinfo=UTC)


def test_append_row_writes_the_header_once(tmp_path):
    path = str(tmp_path / 'a' / 'b' / 'x.csv')
    append_row(path, ['a', 'b'], {'a': '1', 'b': '2'})
    append_row(path, ['a', 'b'], {'a': '3'})
    assert Path(path).read_text() == 'a,b\n1,2\n3,\n'


def test_day_file_names_group_the_products_by_source(tmp_path):
    assert day_file('/f', 'waves', NOW) == '/f/copernicus_marine/waves/waves_2026-11-27.csv'
    assert day_file('/f', 'sea_ice', NOW) == '/f/bremen_amsr2/sea_ice/sea_ice_2026-11-27.csv'
    assert day_file('/f', 'sst_mur', NOW) == '/f/noaa_coastwatch/sst_mur/sst_mur_2026-11-27.csv'
    assert day_file('/f', 'argo', NOW) == '/f/argo/argo_profiles_nearby_2026-11-27.csv'
    assert day_file('/f', 'argo_bgc', NOW) == '/f/argo/argo_bgc_profiles_nearby_2026-11-27.csv'
    assert day_file('/f', 'argo_levels', NOW) == '/f/argo/argo_profile_levels_nearby_2026-11-27.csv'
    assert day_file('/f', 'argo_bgc_levels', NOW) == '/f/argo/argo_bgc_profile_levels_nearby_2026-11-27.csv'
    assert day_file('/f', 'something_new', NOW) == '/f/something_new/something_new_2026-11-27.csv'


def test_readme_describes_only_the_enabled_products():
    text = readme_text(["sst_mur", "argo"], influx_enabled=False)
    assert "sst_mur" in text and "argo_profiles_nearby" in text
    assert "waves/" not in text and "drifters" not in text
    assert "Argo quality flags" in text and "InfluxDB" not in text


def test_readme_without_argo_has_no_flag_table_and_with_influx_says_so():
    text = readme_text(["waves"], influx_enabled=True)
    assert "Argo quality flags" not in text and "InfluxDB" in text


def test_readme_is_written_once(tmp_path):
    write_readme(str(tmp_path), ["sst_mur"], False)
    first = (tmp_path / "README.txt").read_text()
    write_readme(str(tmp_path), ["waves"], False)
    assert (tmp_path / "README.txt").read_text() == first


def test_every_product_has_a_readme_paragraph():
    from free_underway_data.config import PRODUCT_NAMES
    assert set(PRODUCT_NAMES) == set(DOCS)


def test_every_product_has_a_file_layout():
    assert set(registry.PRODUCTS) <= set(registry.FILES)
    assert {'argo_levels', 'argo_bgc_levels'} <= set(registry.FILES)


# --- the attribution in README.txt follows the enabled products (final review M3) ---------------------------------------------
def attribution(products):
    text = readme_text(products, influx_enabled=False)
    return text[text.index("Attribution:"):]


def test_every_product_has_an_attribution():
    from free_underway_data.config import PRODUCT_NAMES
    from free_underway_data.registry import ATTRIBUTION
    assert set(ATTRIBUTION) == set(PRODUCT_NAMES)


def test_a_free_products_only_config_does_not_credit_copernicus():
    text = attribution(["sst_mur", "chlorophyll_noaa20", "argo"])
    assert "Copernicus" not in text and "Bremen" not in text and "OSMC" not in text
    assert "MUR" in text and "VIIRS" in text and "Argo Program" in text


def test_copernicus_is_credited_only_when_a_copernicus_product_is_on():
    for name in ("waves", "sst_ostia", "currents_sea_level", "chlorophyll_copernicus"):
        text = attribution([name])
        assert "E.U. Copernicus Marine Service Information" in text, name
        assert "Argo" not in text and "OSMC" not in text and "NOAA CoastWatch" not in text, name
    assert text.count("E.U. Copernicus Marine Service Information") == 1
    assert attribution(["waves", "sst_ostia"]).count("E.U. Copernicus Marine Service Information") == 1       # once, not per product


def test_each_source_is_credited_only_with_its_own_product():
    assert "University of Bremen" in attribution(["sea_ice"]) and "Argo" not in attribution(["sea_ice"])
    assert "OSMC" in attribution(["drifters"]) and "University of Bremen" not in attribution(["drifters"])
    assert "Argo" in attribution(["argo_bgc"]) and "OSMC" not in attribution(["argo_bgc"])
    assert "VIIRS" not in attribution(["sst_mur"]) and "MUR" not in attribution(["chlorophyll_noaa20"])
    assert attribution(["argo", "argo_bgc"]).count("Argo Program") == 1


def test_all_products_are_credited_and_the_terms_reminder_is_always_there():
    from free_underway_data.config import PRODUCT_NAMES
    text = attribution(list(PRODUCT_NAMES))
    for phrase in ("Copernicus", "Bremen", "MUR", "VIIRS", "Argo", "OSMC"):
        assert phrase in text, phrase
    assert "terms of use" in attribution(["waves"]) and "terms of use" in text
