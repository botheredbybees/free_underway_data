"""Checks of the wiring of the `jsonl` output into the configuration and the command (see docs/sops/add-an-output.md, step 7).

This file is NOT collected by pytest here (its name does not start with `test_`). Copy it to tests/test_jsonl_wiring.py once
the output is wired in. Each test fails if one of the wiring steps was forgotten.
"""
import json

import pytest
import yaml

from free_underway_data import cli, registry
from free_underway_data.config import ConfigError, load_config
from free_underway_data.errors import ProductError


def config(tmp_path, **output):
    return {"voyage": {"source": "fixed", "id": "V1"}, "position": {"source": "fixed", "latitude": -45.0, "longitude": 150.0},
            "output": {"root": str(tmp_path), **output}, "products": {"sst_mur": {}},
            "state_file": str(tmp_path / "state.json"), "cache_dir": str(tmp_path / "cache")}


def write_config(tmp_path, **output):
    (tmp_path / "V1").mkdir(exist_ok=True)
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(config(tmp_path, **output)))
    return str(path)


def good_product(monkeypatch):
    def fetch(now, pos, net, **_):
        return [("sst_mur", ["run_time_utc", "sst_degC"], {"run_time_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "sst_degC": "1.5"})]
    monkeypatch.setitem(registry.PRODUCTS, "sst_mur", fetch)


def bad_product(monkeypatch):
    def fetch(now, pos, net, **_):
        raise ProductError("source down")
    monkeypatch.setitem(registry.PRODUCTS, "sst_mur", fetch)


def run(path, *extra):
    return cli.main(["run", "--config", path, "--now", "2026-11-27T19:45:00Z", *extra])


def test_the_setting_is_accepted_defaults_to_off_and_is_checked(tmp_path):
    assert load_config(config(tmp_path, jsonl=True)).output["jsonl"] is True
    assert load_config(config(tmp_path)).output["jsonl"] is False
    with pytest.raises(ConfigError, match=r"output\.jsonl must be true or false"):
        load_config(config(tmp_path, jsonl="yes please"))
    with pytest.raises(ConfigError, match=r"output\.jsonll is not a known setting"):
        load_config(config(tmp_path, jsonll=True))


def test_a_run_writes_the_file_and_says_so(tmp_path, monkeypatch, capsys):
    good_product(monkeypatch)
    assert run(write_config(tmp_path, jsonl=True)) == 0
    assert "sst_mur ok: 1 row(s); jsonl ok: 1 file(s)" in capsys.readouterr().out
    lines = (tmp_path / "V1" / "satellite_and_argo_data" / "jsonl" / "sst_mur_2026-11-27.jsonl").read_text().splitlines()
    assert json.loads(lines[0])["sst_degC"] == "1.5"


def test_the_output_is_off_by_default_and_a_dry_run_writes_nothing(tmp_path, monkeypatch, capsys):
    good_product(monkeypatch)
    assert run(write_config(tmp_path)) == 0
    assert "jsonl" not in capsys.readouterr().out
    assert run(write_config(tmp_path, jsonl=True), "--dry-run") == 0
    assert not (tmp_path / "V1" / "satellite_and_argo_data" / "jsonl").exists()


def test_a_failure_of_the_output_is_reported_and_does_not_fail_the_run(tmp_path, monkeypatch, capsys):
    good_product(monkeypatch)
    folder = tmp_path / "V1" / "satellite_and_argo_data"
    folder.mkdir(parents=True)
    (folder / "jsonl").write_text("in the way")                # a file where the folder should be
    assert run(write_config(tmp_path, jsonl=True)) == 0
    assert "jsonl error:" in capsys.readouterr().out


def test_a_good_output_does_not_hide_that_every_product_failed(tmp_path, monkeypatch, capsys):
    bad_product(monkeypatch)
    assert run(write_config(tmp_path, jsonl=True)) == 1          # the output says "ok: 0 file(s)"; the exit code is still 1
    assert "sst_mur error: source down" in capsys.readouterr().out
