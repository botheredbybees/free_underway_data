import pytest

from free_underway_data.config import PRODUCT_NAMES, ConfigError, load_config


def minimal(**over):
    cfg = {
        "voyage": {"source": "fixed", "id": "TEST01"},
        "position": {"source": "fixed", "latitude": -45.0, "longitude": 150.0},
        "output": {"root": "/tmp/voyages"},
        "products": {"sst_mur": {}},
    }
    cfg.update(over)
    return cfg


def test_a_minimal_config_loads_with_defaults():
    c = load_config(minimal())
    assert list(c.products) == ["sst_mur"]
    assert c.output["folder"] == "satellite_and_argo_data"
    assert c.output["netcdf"] is False and c.output["influx"]["enabled"] is False
    assert c.position["max_age_hours"] == 3.0
    assert c.skip_voyages == []


def test_home_is_expanded_in_paths():
    c = load_config(minimal())
    assert not c.state_file.startswith("~") and not c.cache_dir.startswith("~")


def test_products_keep_the_registry_order_and_drop_disabled_ones():
    c = load_config(minimal(products={"waves": {}, "argo": {"radius_km": 200}, "sst_mur": {"enabled": False}}))
    assert list(c.products) == ["argo", "waves"]
    assert c.products["argo"] == {"radius_km": 200}


def test_sea_ice_hemisphere_values():
    for h in ("antarctic", "arctic", "both"):
        assert load_config(minimal(products={"sea_ice": {"hemisphere": h}})).products["sea_ice"]["hemisphere"] == h
    assert "sea_ice" not in load_config(minimal(products={"sea_ice": {"hemisphere": "none"}, "waves": {}})).products


def test_sea_ice_hemisphere_defaults_to_antarctic_and_rejects_nonsense():
    assert load_config(minimal(products={"sea_ice": {}})).products["sea_ice"]["hemisphere"] == "antarctic"
    with pytest.raises(ConfigError, match="hemisphere"):
        load_config(minimal(products={"sea_ice": {"hemisphere": "equatorial"}}))


def test_unknown_product_and_unknown_top_level_key_are_named():
    with pytest.raises(ConfigError) as e:
        load_config(minimal(products={"sst_mur": {}, "sea_cucumber": {}}, produkts={}))
    assert "sea_cucumber" in str(e.value) and "produkts" in str(e.value)


def test_all_problems_are_reported_together():
    with pytest.raises(ConfigError) as e:
        load_config({"voyage": {"source": "openvdm"}, "position": {"source": "csv"}, "output": {}, "products": {}})
    text = str(e.value)
    for needle in ("voyage.url", "position.path", "output.root", "no products"):
        assert needle in text


def test_csv_position_needs_its_columns():
    pos = {"source": "csv", "path": "{voyage_dir}/p.csv", "columns": {"time": "t", "latitude": "la"}}
    with pytest.raises(ConfigError, match="longitude"):
        load_config(minimal(position=pos))


def test_numeric_options_must_be_positive():
    with pytest.raises(ConfigError, match="radius_km"):
        load_config(minimal(products={"argo": {"radius_km": 0}}))


def test_voyage_sources():
    for v in ({"source": "command", "run": "echo X1"}, {"source": "date"}, {"source": "openvdm", "url": "http://x/api"}):
        load_config(minimal(voyage=v))
    with pytest.raises(ConfigError, match="voyage.source"):
        load_config(minimal(voyage={"source": "telepathy"}))


def test_a_yaml_file_is_read(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("voyage: {source: fixed, id: V1}\nposition: {source: fixed, latitude: 1, longitude: 2}\n"
                 "output: {root: /x}\nproducts: {argo: {}}\n")
    assert list(load_config(str(p)).products) == ["argo"]


def test_the_registry_names_match_the_config_names():
    from free_underway_data import registry
    assert tuple(registry.PRODUCTS) == PRODUCT_NAMES


def test_products_may_be_a_plain_list_of_names():
    assert list(load_config(minimal(products=["waves", "argo"])).products) == ["argo", "waves"]


def test_a_section_that_is_not_a_block_is_a_config_error_not_a_crash():
    with pytest.raises(ConfigError, match="voyage"):
        load_config(minimal(voyage="fixed"))
    with pytest.raises(ConfigError, match="products"):
        load_config(minimal(products="argo"))
    with pytest.raises(ConfigError, match="products.argo"):
        load_config(minimal(products={"argo": "wide"}))
    with pytest.raises(ConfigError, match="mapping"):
        load_config([])


def test_skip_voyages_must_be_a_list_and_numbers_become_text():
    assert load_config(minimal(skip_voyages=[202627010, "V2"])).skip_voyages == ["202627010", "V2"]
    with pytest.raises(ConfigError, match="skip_voyages"):
        load_config(minimal(skip_voyages="V1"))


def test_a_boolean_is_not_a_number_of_kilometres():
    with pytest.raises(ConfigError, match="radius_km"):
        load_config(minimal(products={"argo": {"radius_km": True}}))


def test_switches_must_be_true_or_false():
    with pytest.raises(ConfigError, match="output.netcdf"):
        load_config(minimal(output={"root": "/x", "netcdf": "sometimes"}))


def test_enabled_influx_output_needs_a_url_and_an_org():
    with pytest.raises(ConfigError) as e:
        load_config(minimal(output={"root": "/x", "influx": {"enabled": True}}))
    assert "output.influx.url" in str(e.value) and "output.influx.org" in str(e.value)
    load_config(minimal(output={"root": "/x", "influx": {"enabled": True, "url": "http://i:8086", "org": "O"}}))
    load_config(minimal(output={"root": "/x", "influx": {"enabled": False}}))


def test_a_missing_config_file_is_a_config_error(tmp_path):
    path = str(tmp_path / "nope.yaml")
    with pytest.raises(ConfigError) as e:
        load_config(path)
    assert path in str(e.value)


def test_a_yaml_syntax_error_is_a_config_error(tmp_path):
    p = tmp_path / "broken.yaml"
    p.write_text("voyage: [unclosed")
    with pytest.raises(ConfigError) as e:
        load_config(str(p))
    assert "YAML" in str(e.value) and str(p) in str(e.value) and "line" in str(e.value)


def test_an_empty_config_file_is_a_config_error_not_a_crash(tmp_path):
    p = tmp_path / "empty.yaml"
    p.write_text("")
    with pytest.raises(ConfigError):
        load_config(str(p))
