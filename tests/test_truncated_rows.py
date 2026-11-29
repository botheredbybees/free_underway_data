"""A half-written last CSV line must never glue to the next row, and never reach the NetCDF or InfluxDB output."""
import datetime as dt
from pathlib import Path

import netCDF4

from free_underway_data import cli, registry
from free_underway_data.sinks import influx as si
from free_underway_data.sinks import netcdf
from free_underway_data.writer import append_rows, day_file

from test_cli import FakeInflux, make_voyage, write_config
from test_netcdf_cf import COLUMNS, make_rows
from test_netcdf_commands import make_cfg

NOW = dt.datetime(2026, 11, 28, tzinfo=dt.timezone.utc)
UTC = dt.timezone.utc
FOLDER = "satellite_and_argo_data"


def waves_file(tmp_path, tail):
    """A waves CSV with a header, two whole rows and `tail` (a cut-off row, no newline) as the last line."""
    cols = COLUMNS["waves"]
    rows = make_rows("waves")[:2]
    d = tmp_path / "V1" / FOLDER / "copernicus_marine" / "waves"
    d.mkdir(parents=True)
    path = d / "waves_2026-11-27.csv"
    lines = [",".join(cols)] + [",".join(r[c] for c in cols) for r in rows]
    path.write_text("\n".join(lines) + "\n" + tail)
    return path


def test_append_rows_starts_a_new_line_when_the_file_ends_in_a_half_row(tmp_path):
    path = tmp_path / "x.csv"
    path.write_text("a,b\n1,2\n3,")
    append_rows(str(path), ["a", "b"], [{"a": "4", "b": "5"}])
    assert path.read_text() == "a,b\n1,2\n3,\n4,5\n"            # the broken row stays broken, on its own line


def test_append_rows_adds_no_blank_line_to_a_file_that_ends_properly(tmp_path):
    path = tmp_path / "x.csv"
    path.write_text("a,b\n1,2\n")
    append_rows(str(path), ["a", "b"], [{"a": "4", "b": "5"}])
    assert path.read_text() == "a,b\n1,2\n4,5\n"
    empty = tmp_path / "e.csv"
    empty.write_text("")
    append_rows(str(empty), ["a", "b"], [{"a": "1", "b": "2"}])
    assert empty.read_text() == "a,b\n1,2\n"


def test_the_netcdf_leaves_out_a_cut_off_row_and_says_so(tmp_path):
    cols = COLUMNS["waves"]
    waves_file(tmp_path, "2026-11-27T22:58:00Z,2026-11-27T22:58:00Z,-60.7,140.3,0.")      # cut off inside a number
    paths = netcdf.build_all(make_cfg(tmp_path), "V1", ["waves"], NOW)
    assert paths.malformed == 1
    with netCDF4.Dataset(paths[0]) as ds:
        assert ds.dimensions["obs"].size == 2
        assert "1 malformed CSV row(s) were left out" in ds.comment
    assert len(cols) > 5


def test_a_row_with_too_many_cells_is_skipped_too(tmp_path):
    waves_file(tmp_path, "2026-11-27T22:58:00Z," + ",".join(["1"] * (len(COLUMNS["waves"]) + 2)) + "\n")
    paths = netcdf.build_all(make_cfg(tmp_path), "V1", ["waves"], NOW)
    assert paths.malformed == 1
    with netCDF4.Dataset(paths[0]) as ds:
        assert ds.dimensions["obs"].size == 2


def test_a_clean_file_has_no_warning_and_no_comment(tmp_path):
    waves_file(tmp_path, "")
    paths = netcdf.build_all(make_cfg(tmp_path), "V1", ["waves"], NOW)
    assert paths.malformed == 0
    with netCDF4.Dataset(paths[0]) as ds:
        assert "comment" not in ds.ncattrs()
    assert netcdf.build_after_run(make_cfg(tmp_path), "V1", ["waves"], NOW) == "ok: 1 file(s)"


def test_build_after_run_and_build_command_report_the_skipped_rows(tmp_path, capsys):
    waves_file(tmp_path, "2026-11-27T22:5")
    assert netcdf.build_after_run(make_cfg(tmp_path), "V1", ["waves"], NOW).endswith(
        "ok: 1 file(s); warning: 1 malformed CSV row(s) skipped")
    assert netcdf.build_command(make_cfg(tmp_path), "V1", ["waves"], NOW) == 0
    assert "warning: waves: 1 malformed CSV row(s) skipped" in capsys.readouterr().out


def test_a_product_with_only_broken_rows_still_reports_them(tmp_path, capsys):
    path = waves_file(tmp_path, "")
    path.write_text(",".join(COLUMNS["waves"]) + "\n2026-11-27T22:5")
    assert netcdf.build_after_run(make_cfg(tmp_path), "V1", ["waves"], NOW) == "ok: 0 file(s); warning: 1 malformed CSV row(s) skipped"


def test_the_influx_backfill_skips_a_cut_off_row_and_reports_it(tmp_path, monkeypatch, capsys):
    cols = COLUMNS["waves"]
    path = waves_file(tmp_path, "2026-11-27T22:58:00Z,2026-11-27T22:58:00Z,-60.7,140.3,0.")
    lines = si.backfill_lines(str(path.parents[2]), "V1", registry.FILES)
    assert len(lines) == 2 and lines.malformed == 1
    influx = FakeInflux()
    monkeypatch.setattr(si, "from_config", lambda c: influx)
    cfg = write_config(tmp_path)
    assert cli.main(["backfill", "--config", cfg, "--voyage", "V1"]) == 0
    out = capsys.readouterr().out
    assert len(influx.lines) == 2 and "2 point(s)" in out and out.rstrip().endswith("; warning: 1 malformed CSV row(s) skipped")
    assert len(cols) > 5
    assert cli.main(["backfill", "--config", cfg, "--voyage", "V1", "--dry-run"]) == 0
    assert capsys.readouterr().out.rstrip().endswith("; warning: 1 malformed CSV row(s) skipped")


def test_the_next_run_does_not_glue_its_row_onto_a_half_row(tmp_path):
    path = waves_file(tmp_path, "2026-11-27T22:5")
    cols = COLUMNS["waves"]
    row = make_rows("waves")[0]
    append_rows(str(path), cols, [row])
    lines = path.read_text().split("\n")
    assert lines[-3] == "2026-11-27T22:5" and lines[-2].startswith("2026-11-27T19:58:00Z") and lines[-1] == ""
    assert netcdf.build_all(make_cfg(tmp_path), "V1", ["waves"], NOW).malformed == 1


def test_argo_and_drifter_files_leave_out_cut_off_rows_and_keep_the_orphan_comment(tmp_path):
    from test_netcdf_profiles import META, write_core, write_drifters
    write_core(tmp_path, orphans=2)
    write_drifters(tmp_path)
    for sub, prefix in (("argo", "argo_profile_levels_nearby"), ("noaa_osmc/drifters", "drifters_nearby")):
        for f in (tmp_path / sub).glob(f"{prefix}_*.csv"):
            f.write_text(f.read_text() + "1900001,12,2026-11-26T10:0")          # a half-written last line
    tally = netcdf.Paths()
    argo = netcdf.build_product(str(tmp_path), "T1", "argo", META, tally)
    drifters = netcdf.build_product(str(tmp_path), "T1", "drifters", META, tally)
    assert tally.malformed == 2
    with netCDF4.Dataset(argo) as ds:
        assert ds.comment == "2 level rows had no profile row and were left out; 1 malformed CSV row(s) were left out"
        assert ds.dimensions["obs"].size == 5
    with netCDF4.Dataset(drifters) as ds:
        assert ds.comment == "1 malformed CSV row(s) were left out" and ds.dimensions["obs"].size == 3
