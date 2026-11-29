"""Argo profile files (contiguous ragged arrays of levels) and drifter trajectories, built from tiny CSVs."""
import csv
import os
from pathlib import Path

import netCDF4
import numpy as np

from free_underway_data import registry
from free_underway_data.sinks import netcdf
from free_underway_data.sources import argo, osmc

META = {"institution": "I", "creator_name": "C", "platform": "P"}
P1 = ("1900001", "12", "2026-11-26T10:00:00Z")
P2 = ("1900002", "3", "2026-11-26T18:00:00Z")
P3 = ("1900003", "7", "2026-11-27T01:00:00Z")


def write(folder, product, columns, rows, day="2026-11-27"):
    subdir, prefix = registry.FILES[product]
    d = Path(folder) / subdir
    d.mkdir(parents=True, exist_ok=True)
    with open(d / f"{prefix}_{day}.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns)
        w.writeheader()
        w.writerows({c: r.get(c, "") for c in columns} for r in rows)


def profile_row(p, bgc=False, **kw):
    row = {"first_seen_utc": "2026-11-27T05:00:00Z", "ship_time_utc": "2026-11-27T05:00:00Z", "ship_latitude": "-62", "ship_longitude": "140",
           "platform_number": p[0], "cycle_number": p[1], "profile_time_utc": p[2], "profile_age_days": "1.2",
           "profile_latitude": "-62.5", "profile_longitude": "140.25", "distance_km": "55.5", "platform_type": "APEX",
           "wmo_inst_type": "846", "pres_dbar": "5.1", "temp_degC": "-1.5", "temp_qc": "1", "psal_psu": "33.9", "psal_qc": "1",
           "source": "TEST"}
    if not bgc:
        row["data_mode"] = "A"
    else:
        row.update({"doxy_umol_kg": "300.5", "doxy_qc": "1", "chla_mg_m3": "0.2", "chla_qc": "2"})
    row.update(kw)
    return row


def level_row(p, pres, temp, temp_qc, psal="33.9", psal_qc="1", **kw):
    row = {"platform_number": p[0], "cycle_number": p[1], "profile_time_utc": p[2], "data_mode": "A", "pres_dbar": pres, "pres_qc": "1",
           "temp_degC": temp, "temp_qc": temp_qc, "psal_psu": psal, "psal_qc": psal_qc, "pres_adjusted_dbar": pres, "pres_adjusted_qc": "1",
           "temp_adjusted_degC": temp, "temp_adjusted_qc": temp_qc, "psal_adjusted_psu": psal, "psal_adjusted_qc": psal_qc}
    row.update(kw)
    return row


def core_levels():
    return [level_row(P1, "5.1", "-1.5", "1"), level_row(P1, "10.2", "", ""), level_row(P1, "15.3", "-1.4", "3"),
            level_row(P2, "4.0", "-1.1", "1"), level_row(P2, "9.0", "-1.2", "1")]


def write_core(folder, with_empty=False, orphans=0):
    profiles = [profile_row(P1), profile_row(P2)] + ([profile_row(P3)] if with_empty else [])
    levels = core_levels() + [level_row(("1999999", "1", "2026-11-20T00:00:00Z"), "3.0", "0.5", "1") for _ in range(orphans)]
    write(folder, "argo", argo.ARGO_COLUMNS, profiles)
    write(folder, "argo_levels", argo.ARGO_LEVEL_COLUMNS, levels)


def write_bgc(folder):
    write(folder, "argo_bgc", argo.ARGO_BGC_COLUMNS, [profile_row(P1, bgc=True), profile_row(P2, bgc=True)])
    levels = []
    for p, pres, doxy, dqc in ((P1, "5.0", "301.25", "1"), (P1, "10.0", "", ""), (P2, "6.0", "299.5", "2")):
        levels.append({"platform_number": p[0], "cycle_number": p[1], "profile_time_utc": p[2], "pres_dbar": pres, "pres_qc": "1",
                       "temp_degC": "-1.3", "temp_qc": "1", "psal_psu": "33.8", "psal_qc": "1", "doxy_umol_kg": doxy, "doxy_qc": dqc,
                       "chla_mg_m3": "0.25", "chla_qc": "1"})
    write(folder, "argo_bgc_levels", argo.ARGO_BGC_LEVEL_COLUMNS, levels)


def drifter_row(code, t, sst, slp="1001.5", country="AU", lat="-62.1"):
    return {"first_seen_utc": "2026-11-27T05:00:00Z", "ship_time_utc": "2026-11-27T05:00:00Z", "ship_latitude": "-62", "ship_longitude": "140",
            "platform_code": code, "obs_time_utc": t, "obs_age_hours": "2.0", "latitude": lat, "longitude": "140.5", "distance_km": "20.1",
            "observation_depth_m": "0.2", "sst_degC": sst, "slp_hPa": slp, "country": country, "source": "TEST"}


def write_drifters(folder):
    rows = [drifter_row("3100002", "2026-11-27T02:00:00Z", "-1.2", country="NZ"),
            drifter_row("3100001", "2026-11-27T03:00:00Z", "-1.0"),     # later than the next row: must be sorted
            drifter_row("3100001", "2026-11-27T01:00:00Z", "", slp="")]
    write(folder, "drifters", osmc.DRIFTER_COLUMNS, rows)


def raw(ds):
    ds.set_auto_mask(False)
    return ds


def chars(v, i):
    return netCDF4.chartostring(v[:])[i].strip()


def test_core_file_structure(tmp_path):
    write_core(tmp_path)
    out = netcdf.build_product(str(tmp_path), "TEST01", "argo", META)
    assert out == str(tmp_path / "netcdf" / "argo_TEST01.nc")
    with raw(netCDF4.Dataset(out)) as ds:
        assert ds.featureType == "profile"
        assert ds.dimensions["profile"].size == 2 and ds.dimensions["obs"].size == 5
        assert list(ds["row_size"][:]) == [3, 2]
        assert ds["row_size"].sample_dimension == "obs"
        assert ds["row_size"].dtype == np.int32
        assert ds["profile_id"].cf_role == "profile_id"
        assert [chars(ds["profile_id"], i) for i in range(2)] == ["1900001:12", "1900002:3"]
        assert list(ds["platform_number"][:]) == [1900001, 1900002] and list(ds["cycle_number"][:]) == [12, 3]
        assert ds["time"].standard_name == "time" and ds["latitude"].standard_name == "latitude"
        assert ds["pres"].standard_name == "sea_water_pressure" and ds["pres"].units == "dbar"
        assert ds["temp"].standard_name == "sea_water_temperature"
        assert ds["psal"].standard_name == "sea_water_practical_salinity"
        assert "temp_adjusted" in ds.variables and "psal_adjusted_qc" in ds.variables
        assert chars(ds["data_mode"], 0) == "A" and chars(ds["platform_type"], 1) == "APEX"
        assert abs(ds["distance_from_ship_km"][0] - 55.5) < 1e-9
        assert ds["time"][0] == netcdf.to_seconds("2026-11-26T10:00:00Z")
        assert not any(v.dtype == str for v in ds.variables.values())      # no NetCDF-4 variable-length strings


def test_levels_keep_csv_order_values_and_flags(tmp_path):
    write_core(tmp_path)
    out = netcdf.build_product(str(tmp_path), "TEST01", "argo", META)
    with raw(netCDF4.Dataset(out)) as ds:
        assert list(ds["pres"][:]) == [5.1, 10.2, 15.3, 4.0, 9.0]
        temp = ds["temp"][:]
        assert temp[0] == -1.5 and np.isnan(temp[1]) and temp[2] == -1.4
        qc = ds["temp_qc"][:]
        assert qc.dtype == np.int8 and list(qc) == [1, -1, 3, 1, 1]       # blank flag = fill, 3 stays 3
        assert ds["temp_qc"]._FillValue == -1
        assert list(ds["temp_qc"].flag_values) == list(range(10)) and ds["temp_qc"].flag_values.dtype == np.int8
        assert ds["temp_qc"].flag_meanings.split()[:3] == ["not_checked", "good", "probably_good"]
        assert len(ds["temp_qc"].flag_meanings.split()) == 10
        assert "standard_name" not in ds["temp_qc"].ncattrs()
        assert ds["temp"].valid_min.dtype == ds["temp"].dtype
    with netCDF4.Dataset(out) as ds:                                      # a reader that masks sees the blank as missing
        assert np.ma.is_masked(ds["temp"][1]) and np.ma.is_masked(ds["temp_qc"][1])
        assert not np.ma.is_masked(ds["temp"][0])


def test_profile_without_levels_has_row_size_zero_and_orphan_levels_are_counted(tmp_path):
    write_core(tmp_path, with_empty=True, orphans=2)
    out = netcdf.build_product(str(tmp_path), "TEST01", "argo", META)
    with raw(netCDF4.Dataset(out)) as ds:
        assert ds.dimensions["profile"].size == 3 and ds.dimensions["obs"].size == 5
        assert list(ds["row_size"][:]) == [3, 2, 0]
        assert "2 level rows had no profile row and were left out" in ds.comment


def test_no_orphans_no_comment_and_no_levels_at_all(tmp_path):
    write(tmp_path, "argo", argo.ARGO_COLUMNS, [profile_row(P1)])
    out = netcdf.build_product(str(tmp_path), "TEST01", "argo", META)
    with raw(netCDF4.Dataset(out)) as ds:
        assert list(ds["row_size"][:]) == [0] and ds.dimensions["obs"].size == 0
        assert "comment" not in ds.ncattrs()


def test_duplicated_profile_and_levels_are_collapsed(tmp_path):
    """After a lost state file the CSVs list a profile twice: keep the first profile row and the first copy of each level row."""
    write(tmp_path, "argo", argo.ARGO_COLUMNS, [profile_row(P1), profile_row(P2)], day="2026-11-27")
    write(tmp_path, "argo", argo.ARGO_COLUMNS, [profile_row(P1, distance_km="99.9", first_seen_utc="2026-11-28T05:00:00Z")], day="2026-11-28")
    lv = core_levels()
    write(tmp_path, "argo_levels", argo.ARGO_LEVEL_COLUMNS, lv, day="2026-11-27")
    write(tmp_path, "argo_levels", argo.ARGO_LEVEL_COLUMNS, [lv[0], lv[1], lv[2], lv[2]], day="2026-11-28")
    out = netcdf.build_product(str(tmp_path), "TEST01", "argo", META)
    with raw(netCDF4.Dataset(out)) as ds:
        assert ds.dimensions["profile"].size == 2
        assert list(ds["row_size"][:]) == [3, 2] and ds.dimensions["obs"].size == 5
        assert ds["distance_from_ship_km"][0] == 55.5                      # the first profile row
        assert list(ds["pres"][:]) == [5.1, 10.2, 15.3, 4.0, 9.0]


def test_distinct_levels_that_differ_in_one_column_are_both_kept(tmp_path):
    write(tmp_path, "argo", argo.ARGO_COLUMNS, [profile_row(P1)])
    write(tmp_path, "argo_levels", argo.ARGO_LEVEL_COLUMNS,
          [level_row(P1, "5.1", "-1.5", "1"), level_row(P1, "5.1", "-1.5", "1", psal="34.0")])
    with raw(netCDF4.Dataset(netcdf.build_product(str(tmp_path), "TEST01", "argo", META))) as ds:
        assert list(ds["row_size"][:]) == [2]


def test_profiles_are_ordered_by_time_then_platform_then_numeric_cycle(tmp_path):
    a, b, c = ("1900005", "9", "2026-11-26T10:00:00Z"), ("1900005", "10", "2026-11-26T10:00:00Z"), ("1900004", "99", "2026-11-26T10:00:00Z")
    write(tmp_path, "argo", argo.ARGO_COLUMNS, [profile_row(b), profile_row(a), profile_row(P1), profile_row(c)])
    write(tmp_path, "argo_levels", argo.ARGO_LEVEL_COLUMNS, [level_row(a, "1", "1", "1"), level_row(b, "2", "2", "1")])
    with raw(netCDF4.Dataset(netcdf.build_product(str(tmp_path), "TEST01", "argo", META))) as ds:
        assert [chars(ds["profile_id"], i) for i in range(4)] == ["1900001:12", "1900004:99", "1900005:9", "1900005:10"]
        assert list(ds["row_size"][:]) == [0, 0, 1, 1]
        assert list(ds["pres"][:]) == [1.0, 2.0]


def test_non_integer_platform_or_cycle_is_fill_and_profile_id_keeps_the_text(tmp_path):
    odd = ("A1", "x", "2026-11-26T10:00:00Z")
    write(tmp_path, "argo", argo.ARGO_COLUMNS, [profile_row(odd)])
    with raw(netCDF4.Dataset(netcdf.build_product(str(tmp_path), "TEST01", "argo", META))) as ds:
        assert list(ds["platform_number"][:]) == [-1] and list(ds["cycle_number"][:]) == [-1]
        assert chars(ds["profile_id"], 0) == "A1:x"


def test_no_profile_rows_gives_no_file(tmp_path):
    for p in ("argo", "argo_bgc", "drifters"):
        assert netcdf.build_product(str(tmp_path), "TEST01", p, META) is None
    write(tmp_path, "argo_levels", argo.ARGO_LEVEL_COLUMNS, core_levels())        # levels alone are not a file
    assert netcdf.build_product(str(tmp_path), "TEST01", "argo", META) is None


def test_bgc_file(tmp_path):
    write_bgc(tmp_path)
    out = netcdf.build_product(str(tmp_path), "TEST01", "argo_bgc", META)
    assert out == str(tmp_path / "netcdf" / "argo_bgc_TEST01.nc")
    with raw(netCDF4.Dataset(out)) as ds:
        assert ds.featureType == "profile"
        assert list(ds["row_size"][:]) == [2, 1]
        assert "data_mode" not in ds.variables
        assert ds["doxy"].standard_name == "moles_of_oxygen_per_unit_mass_in_sea_water" and ds["doxy"].units == "umol kg-1"
        assert list(ds["doxy"][:])[0] == 301.25 and np.isnan(ds["doxy"][1]) and ds["doxy"][2] == 299.5
        assert list(ds["doxy_qc"][:]) == [1, -1, 2]
        assert ds["doxy"].ancillary_variables == "doxy_qc"
        assert list(ds["chla_qc"][:]) == [1, 1, 1]
        for name in ("nitrate", "ph_total", "chla", "bbp700", "downwelling_par"):
            assert name in ds.variables
        assert ds["shallowest_doxy"][0] == 300.5 and ds["shallowest_chla_qc"][0] == 2


def test_drifter_file(tmp_path):
    write_drifters(tmp_path)
    out = netcdf.build_product(str(tmp_path), "TEST01", "drifters", META)
    assert out == str(tmp_path / "netcdf" / "drifters_TEST01.nc")
    with raw(netCDF4.Dataset(out)) as ds:
        assert ds.featureType == "trajectory"
        assert ds.dimensions["trajectory"].size == 2 and ds.dimensions["obs"].size == 3
        assert list(ds["row_size"][:]) == [2, 1] and ds["row_size"].sample_dimension == "obs"
        assert ds["trajectory_id"].cf_role == "trajectory_id"
        assert [chars(ds["trajectory_id"], i) for i in range(2)] == ["3100001", "3100002"]
        assert [chars(ds["country"], i) for i in range(2)] == ["AU", "NZ"]
        t = ds["time"][:]
        assert t[0] < t[1]                                                  # time order inside the first drifter
        assert np.isnan(ds["sst"][0]) and ds["sst"][1] == -1.0 and ds["sst"][2] == -1.2
        assert np.isnan(ds["slp"][0]) and ds["slp"][1] == 1001.5
        assert ds["sst"].standard_name == "sea_water_temperature" and ds["slp"].units == "hPa"
        assert ds["slp"].standard_name == "air_pressure_at_mean_sea_level"
        assert ds["distance_from_ship_km"][0] == 20.1 and ds["observation_depth"][0] == 0.2


def test_drifter_repeat_of_the_same_observation_is_dropped_but_a_different_one_is_kept(tmp_path):
    a = drifter_row("3100001", "2026-11-27T01:00:00Z", "-1.0")
    again = dict(a, first_seen_utc="2026-11-28T05:00:00Z", ship_time_utc="2026-11-28T05:00:00Z")
    other = drifter_row("3100001", "2026-11-27T01:00:00Z", "-0.5")
    write(tmp_path, "drifters", osmc.DRIFTER_COLUMNS, [a, again, other])
    with raw(netCDF4.Dataset(netcdf.build_product(str(tmp_path), "TEST01", "drifters", META))) as ds:
        assert list(ds["row_size"][:]) == [2]


def test_rebuild_gives_identical_arrays_and_leaves_no_temp_file(tmp_path):
    write_core(tmp_path, with_empty=True)
    write_bgc(tmp_path)
    write_drifters(tmp_path)
    for product in ("argo", "argo_bgc", "drifters"):
        out = netcdf.build_product(str(tmp_path), "TEST01", product, META)
        with raw(netCDF4.Dataset(out)) as ds:
            first = {k: np.array(v[:]) for k, v in ds.variables.items()}
        assert netcdf.build_product(str(tmp_path), "TEST01", product, META) == out
        with raw(netCDF4.Dataset(out)) as ds:
            assert set(ds.variables) == set(first)
            for k, v in ds.variables.items():
                assert np.array_equal(np.array(v[:]), first[k], equal_nan=v.dtype.kind == "f"), k
    assert sorted(os.listdir(tmp_path / "netcdf")) == ["argo_TEST01.nc", "argo_bgc_TEST01.nc", "drifters_TEST01.nc"]


def test_build_all_writes_all_three_files(tmp_path):
    from test_netcdf_commands import make_cfg, NOW
    write_core(tmp_path / "V1" / "satellite_and_argo_data")
    write_bgc(tmp_path / "V1" / "satellite_and_argo_data")
    write_drifters(tmp_path / "V1" / "satellite_and_argo_data")
    paths = netcdf.build_all(make_cfg(tmp_path), "V1", ["argo", "argo_bgc", "drifters", "waves"], NOW)
    assert [p.split("/")[-1] for p in paths] == ["argo_V1.nc", "argo_bgc_V1.nc", "drifters_V1.nc"]


def test_a_leftover_tmp_file_from_a_crashed_write_is_overwritten_by_the_next_profile_build(tmp_path):
    write_core(tmp_path)
    out = tmp_path / "netcdf"
    out.mkdir()
    (out / "argo_TEST01.nc.tmp").write_bytes(b"half a file from a crash " * 100)
    path = netcdf.build_product(str(tmp_path), "TEST01", "argo", META)
    assert sorted(p.name for p in out.iterdir()) == [os.path.basename(path)]
    with raw(netCDF4.Dataset(path)) as ds:
        assert ds.dimensions["profile"].size == 2
