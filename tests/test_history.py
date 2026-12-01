"""The `history` command: sampling the past of a voyage from a track file."""
import datetime as dt
import json
import os

import pytest

from free_underway_data import cli, history, registry
from free_underway_data.errors import NoPosition, ProductError
from free_underway_data.position import make_track_reader, read_track
from free_underway_data.sources import argo, coastwatch, osmc

from test_cli import write_config
from test_coastwatch import FakeNet, POS
from test_coastwatch import SST_CSV

UTC = dt.timezone.utc


def T(text):
    return dt.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def write_track(path, rows, header="time_utc,latitude,longitude"):
    path.write_text(header + "\n" + "".join(f"{t},{lat},{lon}\n" for t, lat, lon in rows))
    return str(path)


def hourly(start, hours, lat=-60.0, lon=140.0):
    t0 = T(start)
    return [((t0 + dt.timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ"), lat - h * 0.01, lon) for h in range(hours)]


# --- the track reader -----------------------------------------------------------------------------------------------

def test_the_track_reader_gives_the_nearest_fix_and_its_own_time(tmp_path):
    reader = make_track_reader(write_track(tmp_path / "v.csv", hourly("2026-01-10T00:00:00Z", 6)))
    t, lat, lon = reader("", T("2026-01-10T02:20:00Z"))
    assert t == T("2026-01-10T02:00:00Z") and lat == pytest.approx(-60.02) and lon == 140.0
    assert reader("", T("2026-01-10T02:40:00Z"))[0] == T("2026-01-10T03:00:00Z")


def test_the_track_reader_refuses_a_time_far_from_any_fix(tmp_path):
    reader = make_track_reader(write_track(tmp_path / "v.csv", hourly("2026-01-10T00:00:00Z", 3)))
    with pytest.raises(NoPosition, match="within 90 min"):
        reader("", T("2026-01-10T09:00:00Z"))
    with pytest.raises(NoPosition):
        reader("", T("2026-01-09T20:00:00Z"))         # before the first fix too


def test_a_track_file_with_a_wrong_header_or_no_usable_row_is_refused_with_a_reason(tmp_path):
    with pytest.raises(NoPosition, match="missing: longitude"):
        read_track(write_track(tmp_path / "a.csv", [], header="time_utc,latitude,lon"))
    with pytest.raises(NoPosition, match="no usable position"):
        read_track(write_track(tmp_path / "b.csv", [("not a time", 1, 2), ("2026-01-10T00:00:00Z", 95, 2), ("2026-01-10T01:00:00Z", "x", 2)]))
    with pytest.raises(NoPosition, match="cannot read"):
        read_track(str(tmp_path / "nope.csv"))


def test_bad_rows_are_left_out_and_the_rest_sorted_and_longitude_wrapped(tmp_path):
    rows = [("2026-01-10T02:00:00Z", -60, 190), ("2026-01-10T00:00:00Z", -61, 140), ("junk", 1, 1)]
    track = read_track(write_track(tmp_path / "v.csv", rows))
    assert [p[0] for p in track] == [T("2026-01-10T00:00:00Z"), T("2026-01-10T02:00:00Z")] and track[1][2] == pytest.approx(-170.0)


# --- sample times -----------------------------------------------------------------------------------------------------

def test_daily_samples_are_at_the_chosen_hour_and_inside_the_track():
    got = history.sample_times(T("2026-01-10T13:00:00Z"), T("2026-01-13T11:59:00Z"), 24, 12)
    assert got == [T("2026-01-11T12:00:00Z"), T("2026-01-12T12:00:00Z")]
    assert history.sample_times(T("2026-01-10T12:00:00Z"), T("2026-01-10T12:00:00Z"), 24, 12) == [T("2026-01-10T12:00:00Z")]


def test_three_hourly_samples_are_on_multiples_of_three_from_midnight():
    got = history.sample_times(T("2026-01-10T01:00:00Z"), T("2026-01-10T10:00:00Z"), 3, 12)
    assert got == [T(f"2026-01-10T{h:02d}:00:00Z") for h in (3, 6, 9)]


def test_two_day_steps_and_the_allowed_intervals():
    got = history.sample_times(T("2026-01-10T00:00:00Z"), T("2026-01-16T00:00:00Z"), 48, 6)
    assert got == [T("2026-01-10T06:00:00Z"), T("2026-01-12T06:00:00Z"), T("2026-01-14T06:00:00Z")]
    assert all(history.every_is_valid(n) for n in (1, 2, 3, 4, 6, 8, 12, 24, 48, 72))
    assert not any(history.every_is_valid(n) for n in (0, 5, 7, 10, 18, 25, -3))


# --- the products ask for the data as it was at the sample time --------------------------------------------------------

NOW = T("2026-11-27T19:45:00Z")


def test_mur_in_the_past_asks_for_the_days_up_to_a_day_before_the_sample_and_keeps_the_newest_of_them():
    csv_text = ("time,latitude,longitude,analysed_sst,sea_ice_fraction\nUTC,degrees_north,degrees_east,degree_C,1\n"
                "2026-11-22T09:00:00Z,-43.27,147.56,11.0,NaN\n2026-11-24T09:00:00Z,-43.27,147.56,12.0,NaN\n"
                "2026-11-25T09:00:00Z,-43.27,147.56,99.0,NaN\n")
    net = FakeNet([("jplMURSST41", csv_text)])
    when = T("2026-11-24T12:00:00Z")
    [(_, _, row)] = coastwatch.fetch_sst(when, POS, net, as_of=24)
    # the sample is 24 Nov 12:00; a daily product is used only when a day old: the 22nd, not the 24th (its passes run to the end of that day)
    assert row["product_valid_time_utc"] == "2026-11-22T09:00:00Z" and row["sst_degC"] == "11"
    from urllib.parse import unquote
    assert "[(2026-11-18T12:00:00Z):(2026-11-23T12:00:00Z)]" in unquote(net.urls[0]) and "(last)" not in net.urls[0]


def test_a_live_run_still_asks_for_the_last_time():
    net = FakeNet([("jplMURSST41", SST_CSV)])
    coastwatch.fetch_sst(NOW, POS, net)
    from urllib.parse import unquote
    assert "[(last)]" in unquote(net.urls[0])


def test_ocean_colour_in_the_past_drops_a_day_after_the_sample_that_erddap_snapped_to():
    """Seen with real data: for a gap in the time axis ERDDAP moved the end of the range to a day AFTER the sample."""
    csv_text = ("time,altitude,latitude,longitude,chlor_a\nUTC,m,degrees_north,degrees_east,mg m^-3\n"
                "2026-11-18T12:00:00Z,0.0,-43.27,147.56,0.4\n2026-12-02T12:00:00Z,0.0,-43.27,147.56,9.9\n")
    [(_, _, row)] = coastwatch.fetch_ocean_colour(T("2026-11-27T12:00:00Z"), POS, FakeNet([("noaacwN20VIIRSchlaDaily", csv_text)]), as_of=24)
    assert row["product_valid_time_utc"] == "2026-11-18T12:00:00Z" and row["chlor_a_mg_m3"] == "0.4"


def test_ocean_colour_with_nothing_up_to_the_sample_is_an_error_not_a_future_value():
    csv_text = ("time,altitude,latitude,longitude,chlor_a\nUTC,m,degrees_north,degrees_east,mg m^-3\n"
                "2026-12-02T12:00:00Z,0.0,-43.27,147.56,9.9\n")
    with pytest.raises(ProductError, match="no cells"):
        coastwatch.fetch_ocean_colour(T("2026-11-27T12:00:00Z"), POS, FakeNet([("noaacwN20VIIRSchlaDaily", csv_text)]), as_of=24)


def test_argo_and_drifters_in_the_past_have_an_upper_time_limit_and_a_live_run_does_not():
    from urllib.parse import unquote
    seen = []

    class Net:
        def get(self, url):
            seen.append(unquote(url))
            raise ProductError("HTTP 404")
    argo.argo_profiles_in_range(NOW, -45.0, 150.0, Net(), until=NOW)
    argo.argo_profiles_in_range(NOW, -45.0, 150.0, Net())
    osmc.drifter_fixes_in_range(NOW, -45.0, 150.0, Net(), until=NOW)
    osmc.drifter_fixes_in_range(NOW, -45.0, 150.0, Net())
    assert "&time<=2026-11-27T19:45:00Z" in seen[0] and "&time<=" not in seen[1]
    assert "&time<=2026-11-27T19:45:00Z" in seen[2] and "&time<=" not in seen[3]


def test_daily_drifter_samples_look_back_a_whole_day_not_twelve_hours(monkeypatch):
    got = {}

    def fixes(now, lat, lon, net, radius_km=500, **kw):
        got.update(kw)
        return []
    monkeypatch.setattr(osmc, "drifter_fixes_in_range", fixes)
    osmc.fetch_drifters(NOW, POS, None, state={}, as_of=24)
    assert got == {"hours": 24, "until": NOW}
    got.clear()
    osmc.fetch_drifters(NOW, POS, None, state={})
    assert got == {}                                  # a live run's call is exactly what it was


# --- the whole command, with products that need no internet --------------------------------------------------------------

def fake_table(monkeypatch, calls, bad=(), names=("sea_ice", "waves", "argo")):
    def make(name):
        def product(now, pos, net, **k):
            calls.append((name, now, pos, k.get("as_of")))
            if name in bad and (name, now) in bad_once and not bad_once[(name, now)]:
                bad_once[(name, now)] = True
                raise ProductError("source down")
            return [(name, ["run_time_utc", "ship_time_utc", "v", "source"],
                     {"run_time_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "ship_time_utc": pos[0].strftime("%Y-%m-%dT%H:%M:%SZ"),
                      "v": "1", "source": f"fake {name}"})]
        return product
    bad_once = {}
    monkeypatch.setattr(registry, "PRODUCTS", {n: make(n) for n in names})
    return bad_once


def history_setup(tmp_path, products=("sea_ice", "waves"), netcdf=False, influx=None, **over):
    tracks = tmp_path / "tracks"
    tracks.mkdir()
    write_track(tracks / "VOY01.csv", hourly("2026-01-10T00:00:00Z", 24 * 4))
    out = tmp_path / "out"
    output = {"root": str(tmp_path / "live"), "netcdf": netcdf}
    if influx:
        output["influx"] = influx
    cfg = write_config(tmp_path, products={p: {} for p in products}, output=output,
                       state_file=str(tmp_path / "live_state.json"), **over)
    return cfg, str(tracks), str(out)


def args(cfg, tracks, out, *extra):
    return ["history", "--config", cfg, "--tracks", tracks, "--out-root", out, *extra]


def day_files(out, voyage="VOY01"):
    return sorted(os.path.relpath(os.path.join(d, f), out) for d, _, fs in os.walk(os.path.join(out, voyage)) for f in fs)


def test_history_writes_one_row_per_product_per_day_marked_as_backfilled(tmp_path, monkeypatch, capsys):
    calls = []
    fake_table(monkeypatch, calls)
    cfg, tracks, out = history_setup(tmp_path)
    assert cli.main(args(cfg, tracks, out, "--voyage", "VOY01")) == 0
    said = capsys.readouterr().out
    assert "4 sample(s) every 24 h" in said and "0 failed" in said
    files = day_files(out)
    assert "VOY01/satellite_and_argo_data/bremen_amsr2/sea_ice/sea_ice_2026-01-10.csv" in files   # the first sample, 2026-01-10 12:00
    assert sum(f.endswith(".csv") for f in files) == 8 and "VOY01/satellite_and_argo_data/BACKFILLED.txt" in files
    text = open(os.path.join(out, "VOY01/satellite_and_argo_data/bremen_amsr2/sea_ice/sea_ice_2026-01-11.csv")).read()
    assert text.splitlines()[1] == "2026-01-11T12:00:00Z,2026-01-11T12:00:00Z,1,fake sea_ice [backfilled]"
    assert all(c[3] == 24 for c in calls)                                    # the products were told to look at the past
    assert not os.path.exists(tmp_path / "live")                             # nothing was written to the configured live folder


def test_a_second_run_does_not_repeat_finished_samples_and_a_failed_one_is_tried_again(tmp_path, monkeypatch, capsys):
    calls = []
    once = fake_table(monkeypatch, calls, bad={"waves"})
    once[("waves", T("2026-01-12T12:00:00Z"))] = False
    cfg, tracks, out = history_setup(tmp_path)
    assert cli.main(args(cfg, tracks, out)) == 1                              # one sample failed: exit 1
    first = capsys.readouterr().out
    assert "1 failed" in first and "waves: 1 failed; first: 2026-01-12T12:00:00Z" in first and "Run the same command again" in first
    n = len(calls)
    assert cli.main(args(cfg, tracks, out)) == 0
    assert len(calls) == n + 1 and calls[-1][:2] == ("waves", T("2026-01-12T12:00:00Z"))      # only the failed sample was asked again
    rows = open(os.path.join(out, "VOY01/satellite_and_argo_data/copernicus_marine/waves/waves_2026-01-12.csv")).read().splitlines()
    assert len(rows) == 2                                                     # header and exactly one row


def test_a_day_file_that_was_not_written_by_history_is_left_alone(tmp_path, monkeypatch, capsys):
    calls = []
    fake_table(monkeypatch, calls)
    cfg, tracks, out = history_setup(tmp_path)
    live = os.path.join(out, "VOY01/satellite_and_argo_data/bremen_amsr2/sea_ice")
    os.makedirs(live)
    with open(os.path.join(live, "sea_ice_2026-01-11.csv"), "w") as f:
        f.write("live,file\n1,2\n")
    assert cli.main(args(cfg, tracks, out)) == 0
    assert open(os.path.join(live, "sea_ice_2026-01-11.csv")).read() == "live,file\n1,2\n"
    assert "skipped 1 sample(s) of sea_ice (a file for that day is already there)" in capsys.readouterr().out
    assert not any(c[0] == "sea_ice" and c[1] == T("2026-01-11T12:00:00Z") for c in calls)
    assert any(c[0] == "sea_ice" and c[1] == T("2026-01-12T12:00:00Z") for c in calls)


def test_products_with_no_history_are_skipped_for_the_days_before_their_archive_and_said_so(tmp_path, monkeypatch, capsys):
    calls = []
    fake_table(monkeypatch, calls, names=("sea_ice", "currents_sea_level", "waves"))
    cfg, tracks, out = history_setup(tmp_path, products=("sea_ice", "currents_sea_level", "waves"))
    write_track(tmp_path / "tracks" / "VOY01.csv", hourly("2024-06-29T00:00:00Z", 24 * 4))      # 29 June to 2 July 2024
    assert cli.main(args(cfg, tracks, out)) == 0
    said = capsys.readouterr().out
    assert "currents_sea_level: the provider has no data before 2024-07-01: samples before that day are skipped" in said
    assert "skipped 2 sample(s) of currents_sea_level" in said and "waves: the provider" not in said
    assert sorted(c[1].day for c in calls if c[0] == "currents_sea_level") == [1, 2]
    assert sum(c[0] == "waves" for c in calls) == 4
    text = open(os.path.join(out, "VOY01/satellite_and_argo_data/BACKFILLED.txt")).read()
    assert "currents_sea_level (before 2024-07-01)" in text
    assert cli.main(args(cfg, tracks, out, "--ignore-history-limits")) == 0              # the switch asks for the skipped days as well
    assert sorted(c[1].day for c in calls if c[0] == "currents_sea_level") == [1, 2, 29, 30]      # only the two days not done before


def test_a_sample_time_with_no_nearby_fix_is_counted_and_skipped(tmp_path, monkeypatch, capsys):
    calls = []
    fake_table(monkeypatch, calls)
    cfg, tracks, out = history_setup(tmp_path)
    write_track(tmp_path / "tracks" / "VOY01.csv", hourly("2026-01-10T00:00:00Z", 20) + hourly("2026-01-12T00:00:00Z", 24))   # a gap
    assert cli.main(args(cfg, tracks, out)) == 0
    assert "1 sample time(s) without a position" in capsys.readouterr().out


def test_a_dry_run_says_the_plan_and_writes_and_fetches_nothing(tmp_path, monkeypatch, capsys):
    calls = []
    fake_table(monkeypatch, calls)
    cfg, tracks, out = history_setup(tmp_path)
    assert cli.main(args(cfg, tracks, out, "--dry-run")) == 0
    assert "4 sample(s) every 24 h" in capsys.readouterr().out and calls == [] and not os.path.exists(out)


def test_the_range_and_the_interval_options(tmp_path, monkeypatch, capsys):
    calls = []
    fake_table(monkeypatch, calls)
    cfg, tracks, out = history_setup(tmp_path, products=("waves",))
    assert cli.main(args(cfg, tracks, out, "--every", "12", "--from", "2026-01-11", "--to", "2026-01-11")) == 0
    assert [c[1] for c in calls] == [T("2026-01-11T00:00:00Z"), T("2026-01-11T12:00:00Z")]


def test_history_keeps_its_own_state_and_never_touches_the_live_state_file(tmp_path, monkeypatch):
    fake_table(monkeypatch, [])
    cfg, tracks, out = history_setup(tmp_path)
    assert cli.main(args(cfg, tracks, out)) == 0
    assert not os.path.exists(tmp_path / "live_state.json")
    state = json.load(open(os.path.join(out, ".history_state", "VOY01.json")))
    assert state["history_done"]["waves"][0] == "2026-01-10T12:00:00Z"


def test_all_tracks_in_a_folder_are_done_except_the_skipped_voyages(tmp_path, monkeypatch, capsys):
    fake_table(monkeypatch, [])
    cfg, tracks, out = history_setup(tmp_path, skip_voyages=["VOY02"])
    write_track(tmp_path / "tracks" / "VOY02.csv", hourly("2026-02-10T00:00:00Z", 30))
    write_track(tmp_path / "tracks" / "VOY03.csv", hourly("2026-03-10T00:00:00Z", 30))
    assert cli.main(args(cfg, tracks, out, "--products", "waves")) == 0
    assert os.path.isdir(os.path.join(out, "VOY01")) and os.path.isdir(os.path.join(out, "VOY03")) and not os.path.exists(os.path.join(out, "VOY02"))
    assert cli.main(args(cfg, tracks, out, "--voyage", "VOY02", "--products", "waves")) == 0       # asked for by name: done
    assert os.path.isdir(os.path.join(out, "VOY02"))


@pytest.mark.parametrize("bad", [["--every", "5"], ["--at-hour", "24"], ["--from", "11/01/2026"], ["--voyage", "../x"], ["--voyage", "NOPE"]])
def test_wrong_options_are_a_configuration_error_with_exit_2(tmp_path, monkeypatch, capsys, bad):
    fake_table(monkeypatch, [])
    cfg, tracks, out = history_setup(tmp_path)
    assert cli.main(args(cfg, tracks, out, *bad)) == 2
    assert "configuration error" in capsys.readouterr().out and not os.path.exists(out)


def test_the_output_folder_must_be_named(tmp_path, capsys):
    cfg, tracks, _ = history_setup(tmp_path)
    with pytest.raises(SystemExit) as e:
        cli.main(["history", "--config", cfg, "--tracks", tracks])
    assert e.value.code == 2


def test_a_missing_track_file_is_exit_2_and_a_bad_one_exit_1(tmp_path, monkeypatch, capsys):
    fake_table(monkeypatch, [])
    cfg, tracks, out = history_setup(tmp_path)
    assert cli.main(args(cfg, str(tmp_path / "nowhere"), out)) == 2
    (tmp_path / "tracks" / "VOY01.csv").write_text("a,b\n1,2\n")
    assert cli.main(args(cfg, tracks, out)) == 1
    assert "the header must have the columns" in capsys.readouterr().out


def test_the_netcdf_files_are_built_at_the_end_when_the_config_asks_for_them(tmp_path, monkeypatch, capsys):
    pytest.importorskip("netCDF4")
    calls = []
    fake_table(monkeypatch, calls, names=("waves",))
    from free_underway_data.sinks import netcdf
    seen = {}
    monkeypatch.setattr(netcdf, "build_after_run", lambda cfg, voyage, names, now: seen.update(root=cfg.output["root"], voyage=voyage) or "ok: 0 file(s)")
    cfg, tracks, out = history_setup(tmp_path, products=("waves",), netcdf=True)
    assert cli.main(args(cfg, tracks, out)) == 0
    assert seen == {"root": out, "voyage": "VOY01"} and "netcdf ok: 0 file(s)" in capsys.readouterr().out


# --- found by the independent review of 0.2.0 ---------------------------------------------------------------------------

@pytest.mark.parametrize("zone", ["Australia/Hobart", "UTC", "America/Los_Angeles"])
def test_a_track_time_without_a_zone_is_refused_whatever_the_computers_time_zone(tmp_path, monkeypatch, zone):
    import time
    monkeypatch.setenv("TZ", zone)
    time.tzset()
    try:
        path = write_track(tmp_path / "v.csv", [("2025-11-26T12:00:00", -43, 147), ("2025-11-26T13:00:00Z", -43, 147)])
        with pytest.raises(NoPosition, match="1 time.s. have no time zone.*end in Z"):
            read_track(path)
        ok = write_track(tmp_path / "ok.csv", [("2025-11-26T12:00:00Z", -43, 147), ("2025-11-26T23:00:00+11:00", -43, 147)])
        assert [p[0] for p in read_track(ok)] == [T("2025-11-26T12:00:00Z"), T("2025-11-26T12:00:00Z")]       # an offset is understood
    finally:
        monkeypatch.undo()
        time.tzset()


def test_a_run_that_stops_while_writing_is_found_next_time_and_never_silently_skipped_or_repeated(tmp_path, monkeypatch, capsys):
    calls = []
    fake_table(monkeypatch, calls, names=("sea_ice", "waves"))
    cfg, tracks, out = history_setup(tmp_path)
    real_run = history.runner.run
    state = {"fail": True}

    def flaky(t, voyage, out_root, products, st, **kw):
        if state["fail"] and products == ["waves"] and t == T("2026-01-11T12:00:00Z"):
            raise RuntimeError("cannot write to x.csv: No space left on device")
        return real_run(t, voyage, out_root, products, st, **kw)
    monkeypatch.setattr(history.runner, "run", flaky)
    assert cli.main(args(cfg, tracks, out)) == 1
    said = capsys.readouterr().out
    assert "stopped at 2026-01-11 12:00Z: cannot write to x.csv" in said and "the next run reports this sample as unfinished" in said
    done = json.load(open(os.path.join(out, ".history_state", "VOY01.json")))["history_done"]
    assert done["sea_ice"] == ["2026-01-10T12:00:00Z", "2026-01-11T12:00:00Z"] and done["waves"] == ["2026-01-10T12:00:00Z"]
    state["fail"] = False
    n = len(calls)
    assert cli.main(args(cfg, tracks, out)) == 1                              # not 0: something is unfinished
    said = capsys.readouterr().out
    assert "1 sample(s) are unfinished" in said and "waves|2026-01-11T12:00:00Z" in said and "delete" in said
    assert not any(c_[0] == "waves" and c_[1] == T("2026-01-11T12:00:00Z") for c_ in calls[n:])    # it is not repeated unseen
    rows = open(os.path.join(out, "VOY01/satellite_and_argo_data/bremen_amsr2/sea_ice/sea_ice_2026-01-11.csv")).read().splitlines()
    assert len(rows) == 2                                                     # sea_ice of that day: one row, not two


def test_the_daily_copernicus_datasets_are_asked_up_to_a_day_before_the_sample_and_waves_up_to_the_sample():
    from free_underway_data.sources import copernicus
    asked = {}

    def open_fn(dataset, variables, lat, lon, now, **kw):
        asked[dataset] = now
        raise ProductError("stop here")
    when = T("2025-03-10T12:00:00Z")
    for fetch in (copernicus.fetch_currents_sea_level, copernicus.fetch_waves, copernicus.fetch_chlorophyll_copernicus, copernicus.fetch_sst_ostia):
        with pytest.raises(ProductError):
            fetch(when, POS, None, open_fn=open_fn, as_of=24)
    assert asked[copernicus.CURRENTS_DATASET] == T("2025-03-09T12:00:00Z") == asked[copernicus.CHL_CMEMS_DATASET] == asked[copernicus.SST_OSTIA_DATASET]
    assert asked[copernicus.WAVES_DATASET] == when
    asked.clear()
    with pytest.raises(ProductError):
        copernicus.fetch_currents_sea_level(when, POS, None, open_fn=open_fn)
    assert asked[copernicus.CURRENTS_DATASET] == when                          # a live run is unchanged


def test_a_drifter_whose_track_cannot_be_fetched_fails_the_sample_when_sampling_the_past_and_is_skipped_live(monkeypatch):
    fix = {"platform_code": "1", "time": "2026-11-27T10:00:00Z", "latitude": "-45", "longitude": "150", "distance_km": 5.0}
    monkeypatch.setattr(osmc, "drifter_fixes_in_range", lambda *a, **k: [fix])

    def no_track(*a, **k):
        raise ProductError("HTTP 500")
    monkeypatch.setattr(osmc, "drifter_track", no_track)
    assert osmc.fetch_drifters(NOW, POS, None, state={}) == []                  # live: tried again at the next run
    with pytest.raises(ProductError):
        osmc.fetch_drifters(NOW, POS, None, state={}, as_of=24)                 # past: the next sample would not see it


def test_the_output_folder_may_not_be_the_live_one(tmp_path, monkeypatch, capsys):
    fake_table(monkeypatch, [])
    cfg, tracks, _ = history_setup(tmp_path)
    assert cli.main(args(cfg, tracks, str(tmp_path / "live"))) == 2
    assert "is the folder the live job writes" in capsys.readouterr().out and not os.path.exists(tmp_path / "live")


def test_from_after_to_and_a_stray_file_and_a_skipped_single_file(tmp_path, monkeypatch, capsys):
    fake_table(monkeypatch, [])
    cfg, tracks, out = history_setup(tmp_path, skip_voyages=["VOY01"])
    assert cli.main(args(cfg, tracks, out, "--from", "2026-01-12", "--to", "2026-01-11")) == 2
    assert "--from 2026-01-12 is later than --to 2026-01-11" in capsys.readouterr().out
    (tmp_path / "tracks" / "notes about tracks.csv").write_text("x")
    assert cli.main(args(cfg, tracks, out)) == 2                               # only VOY01 is there, and it is skipped
    said = capsys.readouterr().out
    assert "left out, not named like a voyage ID" in said and "listed under skip_voyages" in said and "no track file to do" in said
    assert cli.main(args(cfg, str(tmp_path / "tracks" / "VOY01.csv"), out)) == 0   # a single file named by the user is done
    assert cli.main(args(cfg, tracks, out, "--every", "6", "--at-hour", "9", "--voyage", "VOY01", "--dry-run")) == 0
    assert "--at-hour is used only when --every is 24 or more" in capsys.readouterr().out


def test_a_sample_just_past_the_end_of_the_track_is_kept_when_a_fix_is_near_enough(tmp_path, monkeypatch):
    calls = []
    fake_table(monkeypatch, calls, names=("waves",))
    cfg, tracks, out = history_setup(tmp_path, products=("waves",))
    write_track(tmp_path / "tracks" / "VOY01.csv", hourly("2026-01-10T00:00:00Z", 12) + [("2026-01-10T11:30:00Z", -60.2, 140.0)])  # ends 11:30
    assert cli.main(args(cfg, tracks, out)) == 0
    assert [c[1] for c in calls] == [T("2026-01-10T12:00:00Z")]


def test_the_readme_lists_every_product_even_when_the_first_sample_skipped_one(tmp_path, monkeypatch):
    fake_table(monkeypatch, [], names=("sea_ice", "currents_sea_level"))
    cfg, tracks, out = history_setup(tmp_path, products=("sea_ice", "currents_sea_level"))
    write_track(tmp_path / "tracks" / "VOY01.csv", hourly("2024-06-29T00:00:00Z", 24 * 4))
    assert cli.main(args(cfg, tracks, out)) == 0
    assert "Absolute dynamic topography" in open(os.path.join(out, "VOY01/satellite_and_argo_data/README.txt")).read()


def test_a_netcdf_build_that_fails_makes_the_exit_code_1(tmp_path, monkeypatch, capsys):
    pytest.importorskip("netCDF4")
    fake_table(monkeypatch, [], names=("waves",))
    from free_underway_data.sinks import netcdf
    monkeypatch.setattr(netcdf, "build_after_run", lambda *a: "error: boom")
    cfg, tracks, out = history_setup(tmp_path, products=("waves",), netcdf=True)
    assert cli.main(args(cfg, tracks, out)) == 1


# --- history into InfluxDB (--influx) -------------------------------------------------------------------------------------

class FakeInflux:
    def __init__(self, fail_on=None):
        self.written, self.fail_on = [], fail_on

    def write(self, lines):
        if self.fail_on and any(self.fail_on in line for line in lines):
            raise history.runner.sinflux.InfluxError("HTTP 503")
        self.written.extend(lines)
        return len(lines)


def influx_setup(tmp_path, monkeypatch, writer):
    fake_table(monkeypatch, [], names=("sea_ice", "waves"))
    monkeypatch.setattr(history.runner.sinflux, "line_for_row", lambda sub, row, voyage: f"{sub},voyage={voyage} v=1 {row['ship_time_utc']}")
    monkeypatch.setattr(cli.sinflux, "from_config", lambda cfg: writer)
    return history_setup(tmp_path)


def test_history_with_influx_sends_each_sample_to_influxdb_and_says_how_many(tmp_path, monkeypatch, capsys):
    writer = FakeInflux()
    cfg, tracks, out = influx_setup(tmp_path, monkeypatch, writer)
    assert cli.main(args(cfg, tracks, out, "--voyage", "VOY01", "--influx")) == 0
    said = capsys.readouterr().out
    assert len(writer.written) == 8 and "0 failed, 8 InfluxDB point(s) written" in said      # 2 products x 4 days
    assert all(line.startswith(("sea_ice,voyage=VOY01", "waves,voyage=VOY01")) for line in writer.written)
    assert sum(f.endswith(".csv") for f in day_files(out)) == 8                              # the CSV files are still the record


def test_history_without_the_influx_option_never_touches_influxdb_even_when_the_config_enables_it(tmp_path, monkeypatch, capsys):
    built = []
    fake_table(monkeypatch, [], names=("sea_ice", "waves"))
    monkeypatch.setattr(cli.sinflux, "from_config", lambda cfg: built.append(cfg) or FakeInflux())
    cfg, tracks, out = history_setup(tmp_path, influx={"enabled": True, "url": "http://x", "org": "o"})
    assert cli.main(args(cfg, tracks, out)) == 0
    assert not built and "InfluxDB point" not in capsys.readouterr().out


def test_the_influx_option_needs_influx_switched_on_and_a_token(tmp_path, monkeypatch, capsys):
    fake_table(monkeypatch, [], names=("sea_ice", "waves"))
    cfg, tracks, out = history_setup(tmp_path)                                                  # output.influx.enabled is false
    assert cli.main(args(cfg, tracks, out, "--influx")) == 2
    assert "--influx needs output.influx.enabled" in capsys.readouterr().out
    monkeypatch.delenv("INFLUX_TOKEN", raising=False)
    (tmp_path / "b").mkdir()
    cfg, tracks, out = history_setup(tmp_path / "b", influx={"enabled": True, "url": "http://x", "org": "o"})
    assert cli.main(args(cfg, tracks, out, "--influx")) == 2
    assert "the token variable INFLUX_TOKEN is not set" in capsys.readouterr().out
    assert not os.path.exists(out)


def test_an_influxdb_failure_stops_the_run_and_the_sample_is_found_unfinished_next_time(tmp_path, monkeypatch, capsys):
    writer = FakeInflux(fail_on="2026-01-11")
    cfg, tracks, out = influx_setup(tmp_path, monkeypatch, writer)
    assert cli.main(args(cfg, tracks, out, "--influx")) == 1
    said = capsys.readouterr().out
    assert "stopped at 2026-01-11 12:00Z: InfluxDB: error: HTTP 503" in said and "the next run reports this sample as unfinished" in said
    writer.fail_on = None
    assert cli.main(args(cfg, tracks, out, "--influx")) == 1                                    # not 0: the sample is unfinished
    assert "sample(s) are unfinished" in capsys.readouterr().out
