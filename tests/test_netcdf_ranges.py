"""warn_out_of_range: reads the file raw, respects the quality flags, never changes a file, and is wired into the commands."""
import datetime as dt

import netCDF4
import numpy as np

from free_underway_data.sinks import netcdf
from free_underway_data.sources import argo

from test_netcdf_commands import make_cfg
from test_netcdf_cf import make_rows, write_csv
from test_netcdf_profiles import META, P1, P2, level_row, profile_row, write

NOW = dt.datetime(2026, 11, 28, tzinfo=dt.timezone.utc)
FOLDER = "satellite_and_argo_data"


def waves_file(tmp_path, height="55.5"):
    rows = make_rows("waves")
    rows[0]["sig_wave_height_m"] = height
    write_csv(tmp_path / "V1" / FOLDER, "waves", rows)
    return netcdf.build_product(str(tmp_path / "V1" / FOLDER), "V1", "waves", META)


def argo_file(tmp_path, bad_flag):
    levels = [level_row(P1, "5.1", "-1.5", "1"), level_row(P1, "10.2", "99.0", bad_flag), level_row(P2, "4.0", "-1.1", "1")]
    folder = tmp_path / "V1" / FOLDER
    write(folder, "argo", argo.ARGO_COLUMNS, [profile_row(P1), profile_row(P2)])
    write(folder, "argo_levels", argo.ARGO_LEVEL_COLUMNS, levels)
    return netcdf.build_product(str(folder), "V1", "argo", META)


def test_a_value_beyond_valid_max_is_reported_and_the_file_keeps_it(tmp_path):
    path = waves_file(tmp_path)
    assert netcdf.warn_out_of_range(path) == ["sig_wave_height: 1 value(s) outside [0.0, 40.0]"]
    with netCDF4.Dataset(path) as ds:
        ds.set_auto_mask(False)
        assert ds["sig_wave_height"][0] == 55.5                  # raw, unchanged
        assert np.isnan(ds["sig_wave_height"][2])                # the empty CSV field is NaN, never reported


def test_the_check_does_not_modify_the_file(tmp_path):
    path = waves_file(tmp_path)
    before = open(path, "rb").read()
    netcdf.warn_out_of_range(path)
    assert open(path, "rb").read() == before


def test_an_in_range_file_gives_an_empty_list(tmp_path):
    assert netcdf.warn_out_of_range(waves_file(tmp_path, height="2.5")) == []


def test_nan_is_never_reported(tmp_path):
    path = waves_file(tmp_path, height="")
    with netCDF4.Dataset(path) as ds:
        ds.set_auto_mask(False)
        assert np.isnan(ds["sig_wave_height"][:]).sum() == 2     # row 0 emptied here, row 2 empty in make_rows
    assert netcdf.warn_out_of_range(path) == []


def test_argo_value_flagged_bad_is_not_reported(tmp_path):
    for flag in ("3", "4"):
        assert netcdf.warn_out_of_range(argo_file(tmp_path, flag)) == [], flag


def test_argo_value_with_a_good_flag_is_reported(tmp_path):
    msgs = netcdf.warn_out_of_range(argo_file(tmp_path, "1"))
    assert "temp: 1 value(s) outside [-2.5, 40.0]" in msgs
    assert "temp_adjusted: 1 value(s) outside [-2.5, 40.0]" in msgs


def test_unflagged_and_other_flags_are_checked(tmp_path):
    for flag in ("", "0", "2", "5", "8", "9"):
        assert "temp: 1 value(s) outside [-2.5, 40.0]" in netcdf.warn_out_of_range(argo_file(tmp_path, flag)), flag


def test_shallowest_value_follows_its_own_flag(tmp_path):
    folder = tmp_path / "V1" / FOLDER
    write(folder, "argo", argo.ARGO_COLUMNS, [profile_row(P1, temp_degC="99", temp_qc="4"), profile_row(P2, temp_degC="99", temp_qc="1")])
    write(folder, "argo_levels", argo.ARGO_LEVEL_COLUMNS, [level_row(P1, "5.1", "-1.5", "1")])
    path = netcdf.build_product(str(folder), "V1", "argo", META)
    assert netcdf.warn_out_of_range(path) == ["shallowest_temp: 1 value(s) outside [-2.5, 40.0]"]


def test_build_after_run_includes_the_warning(tmp_path):
    waves_file(tmp_path)
    assert netcdf.build_after_run(make_cfg(tmp_path), "V1", ["waves"], NOW) == "ok: 1 file(s); warning: 1 variable(s) have values outside their valid range"


def test_build_after_run_without_a_problem_has_no_warning(tmp_path):
    waves_file(tmp_path, height="2.5")
    assert netcdf.build_after_run(make_cfg(tmp_path), "V1", ["waves"], NOW) == "ok: 1 file(s)"


def test_build_command_prints_the_warning_and_returns_zero(tmp_path, capsys):
    write_csv(tmp_path / "V1" / FOLDER, "waves", [dict(r, sig_wave_height_m="55.5") for r in make_rows("waves")])
    assert netcdf.build_command(make_cfg(tmp_path), "V1", ["waves"], NOW) == 0
    out = capsys.readouterr().out
    assert "warning: waves_V1.nc: sig_wave_height: 3 value(s) outside [0.0, 40.0]" in out
