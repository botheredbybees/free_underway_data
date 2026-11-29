"""Checks that only pass once `sst_demo` is registered in every place (see docs/sops/add-a-source.md, step 8).

This file is NOT collected by pytest here (its name does not start with `test_`). Copy it to tests/test_sst_demo_registered.py.
It exists because three places can be forgotten without any existing test failing: the NetCDF description, the InfluxDB
description and the check-command probe. Each test below fails if its place is missing.
"""
import datetime as dt

import pytest
import yaml

from free_underway_data import cli, registry, runner
from free_underway_data.config import ConfigError, load_config
from free_underway_data.sinks import influx, netcdf
from free_underway_data.sources.sst_demo import fetch_sst_demo
from free_underway_data.writer import day_file

UTC = dt.timezone.utc
NOW = dt.datetime(2026, 11, 27, 19, 45, tzinfo=UTC)
POS = (dt.datetime(2026, 11, 27, 19, 18, tzinfo=UTC), -43.26912, 147.56167)
ANSWER = ('time,latitude,longitude,sst\nUTC,degrees_north,degrees_east,degree_C\n'
          '2026-11-26T12:00:00Z,-43.27,147.56,15.5\n2026-11-26T12:00:00Z,-43.28,147.57,15.3\n')


class Answer:
    def __init__(self, text):
        self.text, self.content = text, text.encode()


class StubNet:
    bytes = 0

    def get(self, url):
        return Answer(ANSWER)


def one_row():
    [(sub, _columns, row)] = fetch_sst_demo(NOW, POS, StubNet())
    return sub, row


def config(tmp_path, **products):
    return {"voyage": {"source": "fixed", "id": "V1"}, "position": {"source": "fixed", "latitude": -43.27, "longitude": 147.56},
            "output": {"root": str(tmp_path), "netcdf": True}, "products": products or {"sst_demo": {}},
            "state_file": str(tmp_path / "state.json"), "cache_dir": str(tmp_path / "cache")}


def test_the_product_is_a_known_product_and_its_options_are_checked(tmp_path):
    assert list(load_config(config(tmp_path)).products) == ["sst_demo"]
    with pytest.raises(ConfigError, match=r"products\.sst_demo\.box_deg is not a known setting"):
        load_config(config(tmp_path, sst_demo={"box_deg": 1}))


def test_the_readme_describes_the_product():
    assert "example_erddap/sst_demo/" in registry.readme_text(["sst_demo"], influx_enabled=False)


def test_the_check_command_probes_the_source():
    assert "sst_demo" in cli.SOURCE_URLS


def test_the_influx_description_turns_the_row_into_a_point():
    sub, row = one_row()
    line = influx.line_for_row(sub, row, "V1")
    assert line and line.startswith("sst_demo,voyage=V1,dataset=demoSST ") and "sst_demo_degC=15.5" in line


def test_the_netcdf_description_builds_a_file(tmp_path):
    netCDF4 = pytest.importorskip("netCDF4")
    (tmp_path / "V1").mkdir()
    folder = tmp_path / "V1" / "satellite_and_argo_data"
    runner.run(NOW, "V1", str(tmp_path), ["sst_demo"], {}, net=StubNet(), position=lambda voyage_dir, now: POS)
    assert day_file(str(folder), "sst_demo", NOW).startswith(str(folder / "example_erddap" / "sst_demo"))
    out = netcdf.build_product(str(folder), "V1", "sst_demo", {})
    assert out and out.endswith("netcdf/sst_demo_V1.nc")
    with netCDF4.Dataset(out) as ds:
        assert ds.variables["sst"][0] == pytest.approx(15.5)
        assert ds.variables["sst"].standard_name == "sea_surface_foundation_temperature"


def test_a_whole_run_from_the_command_line(tmp_path, monkeypatch, capsys):
    (tmp_path / "V1").mkdir()
    path = tmp_path / "c.yaml"
    path.write_text(yaml.safe_dump(config(tmp_path)))
    monkeypatch.setattr(cli, "Net", StubNet)
    assert cli.main(["run", "--config", str(path), "--now", "2026-11-27T19:45:00Z"]) == 0
    assert "sst_demo ok: 1 row(s); netcdf ok: 1 file(s)" in capsys.readouterr().out
