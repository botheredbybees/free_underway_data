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
    assert load_config(minimal(skip_voyages=[123456789, "V2"])).skip_voyages == ["123456789", "V2"]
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


# ---- unknown settings are errors (the keys the user wrote, not the merged defaults) ----

def _problems(**over):
    with pytest.raises(ConfigError) as e:
        load_config(minimal(**over))
    return str(e.value).splitlines()


def test_a_misspelled_output_setting_is_named_with_its_full_name_and_the_known_ones():
    assert "- output.netcdff is not a known setting (known: folder, netcdf, influx, root)" in _problems(
        output={"root": "/tmp/v", "netcdff": True})


def test_unknown_keys_are_named_in_every_block():
    cases = [
        ({"position": {"source": "fixed", "latitude": -45, "longitude": 150, "max_age_hourz": 3}}, "position.max_age_hourz"),
        ({"voyage": {"source": "fixed", "id": "X1", "idd": "X2"}}, "voyage.idd"),
        ({"output": {"root": "/tmp/v", "influx": {"enabled": False, "urll": "http://x"}}}, "output.influx.urll"),
        ({"metadata": {"institute": "x"}}, "metadata.institute"),
        ({"accounts": {"env_fil": "x"}}, "accounts.env_fil"),
        ({"products": {"sea_ice": {"hemispher": "both"}}}, "products.sea_ice.hemispher"),
        ({"products": {"argo": {"raduis_km": 5}}}, "products.argo.raduis_km"),
        ({"products": {"drifters": {"days": 5}}}, "products.drifters.days"),
        ({"products": {"waves": {"radius_km": 5}}}, "products.waves.radius_km"),
    ]
    for over, name in cases:
        assert any(p.startswith(f"- {name} is not a known setting (known: ") for p in _problems(**over)), name


def test_a_key_that_belongs_to_another_source_is_unknown_for_this_one():
    problems = _problems(position={"source": "csv", "path": "p.csv", "columns": {"time": "t", "latitude": "a", "longitude": "b"},
                                   "latitude": -45})
    assert any(p.startswith("- position.latitude is not a known setting (known: ") and "path" in p for p in problems)
    problems = _problems(position={"source": "csv", "path": "p.csv", "columns": {"time": "t", "latitude": "a", "longitude": "b", "depth": "d"}})
    assert any(p.startswith("- position.columns.depth is not a known setting") for p in problems)


def test_unknown_keys_are_reported_together_with_other_problems():
    problems = _problems(output={"netcdff": True}, products={"sst_mur": {"x": 1}})
    text = "\n".join(problems)
    assert "output.root is required" in text and "output.netcdff" in text and "products.sst_mur.x" in text


def test_credentials_in_the_accounts_block_get_their_own_message():
    for key in ("password", "passwd", "secret", "token", "username", "user", "api_key", "apikey"):
        problems = _problems(accounts={key: "hunter2"})
        assert (f"- accounts.{key}: credentials never go in this file; put them in the file named by accounts.env_file "
                "(see docs/sops/credentials.md)") in problems
        assert "hunter2" not in "\n".join(problems)


def test_every_documented_setting_still_loads():
    c = load_config({
        "voyage": {"source": "openvdm", "url": "http://x/getCruiseID"},
        "position": {"source": "csv", "path": "p.csv", "columns": {"time": "t", "latitude": "a", "longitude": "b"},
                     "time_format": "%Y", "max_age_hours": 2},
        "output": {"root": "/r", "folder": "f", "netcdf": True,
                   "influx": {"enabled": True, "url": "http://i", "org": "o", "bucket": "b", "token_env": "T"}},
        "accounts": {"env_file": "~/x.env"}, "metadata": {"institution": "i", "creator_name": "c", "platform": "p"},
        "products": {"sea_ice": {"enabled": True, "hemisphere": "both"}, "argo": {"radius_km": 5, "days": 3},
                     "argo_bgc": {"radius_km": 5, "days": 3}, "drifters": {"radius_km": 5}, "waves": {"enabled": True}},
    })
    assert list(c.products) == ["sea_ice", "argo", "argo_bgc", "drifters", "waves"]
    load_config({"voyage": {"source": "command", "run": "echo X"}, "position": {"source": "influx", "url": "u", "org": "o",
                 "query": "q", "token_env": "T"}, "output": {"root": "/r"}, "products": ["waves"]})
    load_config({"voyage": {"source": "date"}, "position": {"source": "erddap", "url": "u", "dataset": "d",
                 "columns": {"time": "t", "latitude": "a", "longitude": "b"}}, "output": {"root": "/r"}, "products": ["waves"]})


def test_the_config_notes_a_sea_ice_hemisphere_that_was_left_to_the_default():
    note = "sea_ice: hemisphere not set, using antarctic"
    assert load_config(minimal(products={"sea_ice": {}})).notes == [note]
    assert load_config(minimal(products=["sea_ice"])).notes == [note]
    assert load_config(minimal(products={"sea_ice": None, "waves": {}})).notes == [note]
    for given in ("antarctic", "arctic", "both"):                       # said in the file, even if it is the default value
        assert load_config(minimal(products={"sea_ice": {"hemisphere": given}})).notes == []
    assert load_config(minimal(products={"waves": {}})).notes == []       # sea ice not enabled
    assert load_config(minimal(products={"sea_ice": {"enabled": False}, "waves": {}})).notes == []
    assert load_config(minimal(products={"sea_ice": {}})).products["sea_ice"]["hemisphere"] == "antarctic"   # behaviour unchanged
