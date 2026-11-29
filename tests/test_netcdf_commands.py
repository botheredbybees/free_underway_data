import builtins
import datetime as dt
import sys

import netCDF4

from free_underway_data.config import Config
from free_underway_data.sinks import netcdf

from test_netcdf_cf import make_rows, write_csv

NOW = dt.datetime(2026, 11, 28, tzinfo=dt.timezone.utc)


def make_cfg(tmp_path):
    return Config(voyage={}, position={}, output={"root": str(tmp_path), "folder": "satellite_and_argo_data", "netcdf": True, "influx": {}},
                  products={}, accounts={}, metadata={"institution": "I", "creator_name": "C", "platform": "P"},
                  skip_voyages=[], state_file="", cache_dir="")


def test_build_all_writes_one_file_per_product_that_has_data(tmp_path):
    cfg = make_cfg(tmp_path)
    write_csv(tmp_path / "V1" / "satellite_and_argo_data", "waves", make_rows("waves"))
    paths = netcdf.build_all(cfg, "V1", ["waves", "sst_mur"], NOW)
    assert [p.split("/")[-1] for p in paths] == ["waves_V1.nc"]
    assert paths[0].endswith("V1/satellite_and_argo_data/netcdf/waves_V1.nc")
    with netCDF4.Dataset(paths[0]) as ds:
        assert ds.institution == "I" and ds.id == "V1"


def test_build_command_says_no_data_yet_and_returns_zero(tmp_path, capsys):
    assert netcdf.build_command(make_cfg(tmp_path), "V1", ["waves"], NOW) == 0
    assert "no data yet" in capsys.readouterr().out


def test_build_command_lists_files(tmp_path, capsys):
    write_csv(tmp_path / "V1" / "satellite_and_argo_data", "waves", make_rows("waves"))
    assert netcdf.build_command(make_cfg(tmp_path), "V1", ["waves"], NOW) == 0
    assert "waves_V1.nc" in capsys.readouterr().out


def test_build_command_without_netcdf4_returns_one_with_install_hint(tmp_path, capsys, monkeypatch):
    real = builtins.__import__

    def fake(name, *a, **k):
        if name == "netCDF4":
            raise ImportError("no netCDF4")
        return real(name, *a, **k)
    monkeypatch.setattr(builtins, "__import__", fake)
    assert netcdf.build_command(make_cfg(tmp_path), "V1", ["waves"], NOW) == 1
    assert "free_underway_data[netcdf]" in capsys.readouterr().out


def test_build_after_run_reports_ok_and_never_raises(tmp_path, monkeypatch):
    cfg = make_cfg(tmp_path)
    write_csv(tmp_path / "V1" / "satellite_and_argo_data", "waves", make_rows("waves"))
    assert netcdf.build_after_run(cfg, "V1", ["waves"], NOW) == "ok: 1 file(s)"

    def boom(*a, **k):
        raise RuntimeError("disk full")
    monkeypatch.setattr(netcdf, "build_product", boom)
    assert netcdf.build_after_run(cfg, "V1", ["waves"], NOW) == "error: RuntimeError: disk full"


def test_build_after_run_survives_a_bad_csv(tmp_path):
    cfg = make_cfg(tmp_path)
    rows = make_rows("waves")
    rows[0]["ship_time_utc"] = "not a time"
    write_csv(tmp_path / "V1" / "satellite_and_argo_data", "waves", rows)
    assert netcdf.build_after_run(cfg, "V1", ["waves"], NOW).startswith("error:")


def test_a_leftover_tmp_file_from_a_crashed_write_is_overwritten_by_the_next_build(tmp_path):
    # second review, test gap: a crash between opening `<name>.nc.tmp` and renaming it leaves the .tmp behind; the next build
    # opens it with mode "w" (truncating), writes the real file and renames it away, so nothing stale is left or read
    cfg = make_cfg(tmp_path)
    write_csv(tmp_path / "V1" / "satellite_and_argo_data", "waves", make_rows("waves"))
    out = tmp_path / "V1" / "satellite_and_argo_data" / "netcdf"
    out.mkdir(parents=True)
    (out / "waves_V1.nc.tmp").write_bytes(b"half a file from a crash " * 100)
    [path] = netcdf.build_all(cfg, "V1", ["waves"], NOW)
    assert sorted(p.name for p in out.iterdir()) == ["waves_V1.nc"]
    with netCDF4.Dataset(path) as ds:
        assert ds.id == "V1" and ds.dimensions["obs"].size == 3


def test_a_crash_while_writing_leaves_the_earlier_good_file_alone(tmp_path, monkeypatch):
    cfg = make_cfg(tmp_path)
    write_csv(tmp_path / "V1" / "satellite_and_argo_data", "waves", make_rows("waves"))
    [path] = netcdf.build_all(cfg, "V1", ["waves"], NOW)
    good = open(path, "rb").read()

    def boom(*a, **k):
        raise RuntimeError("disk gone")
    monkeypatch.setattr(netcdf, "set_var_attrs", boom)      # raised inside the open file
    assert netcdf.build_after_run(cfg, "V1", ["waves"], NOW).startswith("error: RuntimeError")
    assert open(path, "rb").read() == good
