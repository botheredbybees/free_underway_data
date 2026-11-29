import datetime as dt

import pytest

from free_underway_data.errors import NoPosition
from free_underway_data.position import make_position_reader, read_position


LEGACY = dict(columns=("_time", "latitude-[deg]", "longitude-[deg]"), time_format="%Y-%m-%d %H:%M")
UTC = dt.timezone.utc


NOW = dt.datetime(2026, 11, 27, 19, 45, tzinfo=UTC)


def write_position_csv(path, rows, header='_time,latitude_1-[x],latitude-[deg],longitude-[deg],other'):
    path.write_text(header + '\n' + '\n'.join(rows) + '\n')
    return path


def test_read_position_takes_the_last_valid_row(tmp_path):
    p = write_position_csv(tmp_path / 'p.csv', ['2026-11-27 19:16,1,-43.2,147.5,x', '2026-11-27 19:17,1,-43.3,147.6,x'])
    t, lat, lon = read_position(p, NOW, **LEGACY)
    assert (lat, lon) == (-43.3, 147.6)
    assert t == dt.datetime(2026, 11, 27, 19, 17, tzinfo=UTC)


def test_read_position_skips_a_half_written_and_a_nan_last_line(tmp_path):
    p = write_position_csv(tmp_path / 'p.csv', ['2026-11-27 19:17,1,-43.3,147.6,x', '2026-11-27 19:18,1,nan,nan,x',
                                                '2026-11-27 19:19,1,-43'])
    assert read_position(p, NOW, **LEGACY)[1:] == (-43.3, 147.6)


def test_read_position_refuses_an_old_position(tmp_path):
    p = write_position_csv(tmp_path / 'p.csv', ['2026-11-27 10:00,1,-43.3,147.6,x'])
    with pytest.raises(NoPosition, match='h old'):
        read_position(p, NOW, **LEGACY)


def test_read_position_needs_the_columns_and_the_file(tmp_path):
    p = write_position_csv(tmp_path / 'p.csv', ['2026-11-27 19:17,1,2'], header='_time,a,b')
    with pytest.raises(NoPosition, match='columns'):
        read_position(p, NOW, **LEGACY)
    with pytest.raises(NoPosition, match='cannot read'):
        read_position(tmp_path / 'missing.csv', NOW, **LEGACY)


def test_read_position_wraps_longitude_to_180(tmp_path):
    p = write_position_csv(tmp_path / 'p.csv', ['2026-11-27 19:17,1,-60,190,x'])
    assert read_position(p, NOW, **LEGACY)[2] == pytest.approx(-170.0)


def test_csv_reader_uses_the_configured_columns_and_voyage_dir(tmp_path):
    (tmp_path / "v1").mkdir()
    (tmp_path / "v1" / "pos.csv").write_text("when,la,lo\n2026-11-27 19:17,-43.3,147.6\n")
    cfg = {"source": "csv", "path": "{voyage_dir}/pos.csv", "columns": {"time": "when", "latitude": "la", "longitude": "lo"},
           "time_format": "%Y-%m-%d %H:%M", "max_age_hours": 3.0}
    t, lat, lon = make_position_reader(cfg)(str(tmp_path / "v1"), NOW)
    assert (lat, lon) == (-43.3, 147.6)


def test_fixed_reader_returns_now_and_the_given_point():
    t, lat, lon = make_position_reader({"source": "fixed", "latitude": -60, "longitude": 140})("/x", NOW)
    assert (t, lat, lon) == (NOW, -60.0, 140.0)


class Resp:
    def __init__(self, text, status=200):
        self.text, self.status_code = text, status

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.HTTPError(str(self.status_code))


def test_erddap_reader_takes_the_newest_row_and_refuses_an_old_one():
    cfg = {"source": "erddap", "url": "https://e.example/erddap", "dataset": "ship", "max_age_hours": 3.0,
           "columns": {"time": "time", "latitude": "latitude", "longitude": "longitude"}}
    seen = []

    def get(url, timeout):
        seen.append(url)
        return Resp("time,latitude,longitude\nUTC,degrees_north,degrees_east\n2026-11-27T19:30:00Z,-50.5,120.25\n")

    t, lat, lon = make_position_reader(cfg, get=get)("/x", NOW)
    assert (lat, lon) == (-50.5, 120.25) and "orderByMax" in seen[0] and "tabledap/ship.csv" in seen[0]
    old = lambda url, timeout: Resp("time,latitude,longitude\nUTC,a,b\n2026-11-27T01:00:00Z,-50,120\n")
    with pytest.raises(NoPosition, match="h old"):
        make_position_reader(cfg, get=old)("/x", NOW)


def test_influx_reader_reads_the_last_row_of_the_annotated_csv():
    cfg = {"source": "influx", "url": "http://i.example:8086", "org": "O", "token_env": "T", "max_age_hours": 3.0,
           "query": "from(bucket:\"b\") |> last()"}
    body = "#datatype,string,long\n,result,table,_time,latitude,longitude\n,_result,0,2026-11-27T19:40:00Z,-44.5,150.5\n"
    posted = {}

    def post(url, params, headers, json, timeout):
        posted.update(url=url, auth=headers["Authorization"], q=json["query"])
        return Resp(body)

    t, lat, lon = make_position_reader(cfg, post=post, environ={"T": "secret"})("/x", NOW)
    assert (lat, lon) == (-44.5, 150.5) and posted["auth"] == "Token secret" and posted["url"].endswith("/api/v2/query")


# --- a position line cut off mid-number is never used (final review C1) -----------------------------------------

HEAD = 'time_utc,latitude_deg,longitude_deg,tsg_temp,sal'
CUT_COLS = dict(columns=("time_utc", "latitude_deg", "longitude_deg"), time_format="%Y-%m-%d %H:%M")


def _raw(tmp_path, text):
    p = tmp_path / 'pos.csv'
    p.write_text(text)
    return p


def test_a_last_line_cut_inside_the_longitude_is_not_used(tmp_path):
    p = _raw(tmp_path, HEAD + '\n2026-11-27 19:40,-60.50000,140.12345,1.2,34.1\n2026-11-27 19:41,-60.50010,140.12')
    assert read_position(p, NOW, **CUT_COLS)[1:] == (-60.5, 140.12345)      # the complete line before it


def test_a_last_line_cut_inside_the_latitude_is_not_used(tmp_path):
    # longitude first, so the latitude is the last needed cell and a cut inside it still leaves enough cells
    head = 'time_utc,longitude_deg,latitude_deg,tsg_temp'
    p = _raw(tmp_path, head + '\n2026-11-27 19:40,140.12345,-60.50000,1.2\n2026-11-27 19:41,140.12350,-6')
    assert read_position(p, NOW, **CUT_COLS)[1:] == (-60.5, 140.12345)
    assert read_position(p, NOW, **CUT_COLS)[0].minute == 40


def test_a_cut_line_with_all_the_cells_but_a_cut_number_is_not_used(tmp_path):
    # the reviewer's case: 14 of 140.12345, with the later cells missing and also with them present but cut
    p = _raw(tmp_path, HEAD + '\n2026-11-27 19:40,-60.50000,140.12345,1.2,34.1\n2026-11-27 19:41,-60.50010,14')
    assert read_position(p, NOW, **CUT_COLS)[2] == 140.12345
    p = _raw(tmp_path, HEAD + '\n2026-11-27 19:40,-60.50000,140.12345,1.2,34.1\n2026-11-27 19:41,-60.50010,14,1.2,34')
    assert read_position(p, NOW, **CUT_COLS)[2] == 140.12345           # all five cells, but the file does not end with a newline


def test_a_file_ending_exactly_on_a_newline_still_uses_its_last_line(tmp_path):
    p = _raw(tmp_path, HEAD + '\n2026-11-27 19:40,-60.50000,140.12345,1.2,34.1\n2026-11-27 19:41,-60.50010,140.12350,1.2,34.1\n')
    assert read_position(p, NOW, **CUT_COLS)[1:] == (-60.5001, 140.1235)


def test_a_file_with_only_a_cut_line_has_no_position(tmp_path):
    p = _raw(tmp_path, HEAD + '\n2026-11-27 19:41,-60.50010,14')
    with pytest.raises(NoPosition, match='no valid position'):
        read_position(p, NOW, **CUT_COLS)


def test_a_line_with_the_wrong_number_of_cells_is_skipped(tmp_path):
    p = _raw(tmp_path, HEAD + '\n2026-11-27 19:40,-60.50000,140.12345,1.2,34.1\n2026-11-27 19:41,-60.50010,140.5,1.2,34.1,extra\n')
    assert read_position(p, NOW, **CUT_COLS)[1:] == (-60.5, 140.12345)


# --- the header and the rows are read as CSV (second review I-C, M-11) -------------------------------------------------

TIME_FORMAT = "%Y-%m-%d %H:%M"
TRAILING = 'time_utc,latitude,longitude,speed,'                 # a header with a trailing comma: an empty last column name
CSV_COLS = dict(columns=('time_utc', 'latitude', 'longitude'), time_format=TIME_FORMAT)


def at(path, text, now=NOW):
    path.write_bytes(text if isinstance(text, bytes) else text.encode())
    return read_position(path, now, **CSV_COLS)


def test_a_header_with_a_trailing_comma_and_rows_with_it_is_read(tmp_path):
    t, lat, lon = at(tmp_path / 'p.csv', TRAILING + '\n2026-11-27 19:40,-60.5,140.1,9.1,\n2026-11-27 19:41,-60.6,140.2,9.2,\n')
    assert (lat, lon, t.minute) == (-60.6, 140.2, 41)


def test_a_header_with_a_trailing_comma_and_rows_without_it_is_read(tmp_path):
    t, lat, lon = at(tmp_path / 'p.csv', TRAILING + '\n2026-11-27 19:40,-60.5,140.1,9.1\n2026-11-27 19:41,-60.6,140.2,9.2\n')
    assert (lat, lon, t.minute) == (-60.6, 140.2, 41)


def test_an_empty_last_value_in_a_row_is_a_real_cell_not_trimmed(tmp_path):
    # the header has no trailing comma, so a row ending in a comma has one cell too many and is skipped: empty cells are not stripped
    head = 'time_utc,latitude,longitude,speed'
    p = tmp_path / 'p.csv'
    t, lat, lon = at(p, head + '\n2026-11-27 19:40,-60.5,140.1,9.1\n2026-11-27 19:41,-60.6,140.2,\n')
    assert (lat, lon, t.minute) == (-60.6, 140.2, 41)                 # four cells, the last one empty: a complete row
    t, lat, lon = at(p, head + '\n2026-11-27 19:40,-60.5,140.1,9.1\n2026-11-27 19:41,-60.6,140.2,9.1,\n')
    assert t.minute == 40                                              # five cells for a four-column header: skipped


def test_a_cut_line_is_still_refused_with_a_trailing_comma_header(tmp_path):
    t, lat, lon = at(tmp_path / 'p.csv', TRAILING + '\n2026-11-27 19:40,-60.5,140.1,9.1,\n2026-11-27 19:41,-60.6,14')
    assert (lat, lon, t.minute) == (-60.5, 140.1, 40)
    t, lat, lon = at(tmp_path / 'p.csv', TRAILING + '\n2026-11-27 19:40,-60.5,140.1,9.1,\n2026-11-27 19:41,-60.6,14\n')
    assert t.minute == 40                                              # too few cells even with the newline


def test_a_quoted_comma_in_a_field_does_not_break_the_row(tmp_path):
    head = 'time_utc,latitude,longitude,note'
    t, lat, lon = at(tmp_path / 'p.csv', head + '\n2026-11-27 19:40,-60.5,140.1,"a,b"\n2026-11-27 19:41,-60.6,140.2,"x, y, z"\n')
    assert (lat, lon, t.minute) == (-60.6, 140.2, 41)
    t, lat, lon = at(tmp_path / 'q.csv', 'time_utc,"note, long",latitude,longitude\n2026-11-27 19:41,"a,b",-60.6,140.2\n')
    assert (lat, lon, t.minute) == (-60.6, 140.2, 41)                 # a quoted comma in the header name too


def test_crlf_line_endings_are_read(tmp_path):
    t, lat, lon = at(tmp_path / 'p.csv', 'time_utc,latitude,longitude\r\n2026-11-27 19:40,-60.5,140.1\r\n2026-11-27 19:41,-60.6,140.2\r\n')
    assert (lat, lon, t.minute) == (-60.6, 140.2, 41)


def test_a_file_that_ends_with_a_lone_cr_counts_as_terminated(tmp_path):
    t, lat, lon = at(tmp_path / 'p.csv', 'time_utc,latitude,longitude\r2026-11-27 19:40,-60.5,140.1\r2026-11-27 19:41,-60.6,140.2\r')
    assert (lat, lon, t.minute) == (-60.6, 140.2, 41)                 # the last line is complete: a CR ended it
    t, lat, lon = at(tmp_path / 'q.csv', 'time_utc,latitude,longitude\r2026-11-27 19:40,-60.5,140.1\r2026-11-27 19:41,-60.6,140.2')
    assert t.minute == 40                                              # no ending at all: the last line may be cut off


def test_a_blank_trailing_line_is_ignored(tmp_path):
    t, lat, lon = at(tmp_path / 'p.csv', 'time_utc,latitude,longitude\n2026-11-27 19:40,-60.5,140.1\n\n\n')
    assert (lat, lon, t.minute) == (-60.5, 140.1, 40)


def test_a_utf8_bom_at_the_start_does_not_hide_the_first_column(tmp_path):
    t, lat, lon = at(tmp_path / 'p.csv', b'\xef\xbb\xbftime_utc,latitude,longitude\n2026-11-27 19:40,-60.5,140.1\n')
    assert (lat, lon, t.minute) == (-60.5, 140.1, 40)


def test_a_real_shaped_130_column_file_behaves_as_before(tmp_path):
    names = ['_time'] + [f'sensor_{i}-[u]' for i in range(1, 127)] + ['latitude-[deg]', 'longitude-[deg]', 'last']     # 130 columns
    assert len(names) == 130

    def row(minute, lat, lon):
        cells = [f'2026-11-27 19:{minute:02d}'] + ['1.5'] * 126 + [lat, lon, '7']
        return ','.join(cells)
    head = ','.join(names)
    p = tmp_path / 'p.csv'
    cols = dict(columns=('_time', 'latitude-[deg]', 'longitude-[deg]'), time_format=TIME_FORMAT)
    p.write_text(head + '\n' + row(40, '-60.5', '140.1') + '\n' + row(41, '-60.6', '140.2') + '\n')
    assert read_position(p, NOW, **cols)[1:] == (-60.6, 140.2)
    p.write_text(head + '\n' + row(40, '-60.5', '140.1') + '\n' + row(41, '-60.6', '140.2')[:-30])        # cut off: no newline
    assert read_position(p, NOW, **cols)[1:] == (-60.5, 140.1)
    p.write_text(head + '\n' + row(40, '-60.5', '140.1') + '\n' + row(41, '-60.6', '140.2') + ',extra\n')   # one cell too many
    assert read_position(p, NOW, **cols)[1:] == (-60.5, 140.1)


# --- every position source is range-checked (final review I1) ----------------------------------------------------

from free_underway_data.position import validate_position
from free_underway_data.config import ConfigError, load_config


@pytest.mark.parametrize('lat,lon,msg', [(-999, -999, '-999'), (-60.5, 361, '361'), (-95, 10, '-95'), (91, 10, '91'),
                                         (float('nan'), 10, 'nan'), (10, float('inf'), 'inf'), (None, 10, 'None'), ('x', 10, "'x'")])
def test_validate_position_refuses_values_that_cannot_be_a_position(lat, lon, msg):
    with pytest.raises(NoPosition, match=msg.replace('.', r'\.')):
        validate_position(NOW, lat, lon)


def test_validate_position_wraps_the_longitude_and_keeps_good_values():
    assert validate_position(NOW, '-60.5', '200.25') == (NOW, -60.5, pytest.approx(-159.75))
    assert validate_position(NOW, 10, 350)[2] == pytest.approx(-10.0)
    assert validate_position(NOW, 90, -360)[2] == pytest.approx(0.0)
    assert validate_position(NOW, -60.5, 140.25) == (NOW, -60.5, 140.25)


def _erddap_cfg():
    return {"source": "erddap", "url": "https://e.example/erddap", "dataset": "ship", "max_age_hours": 3.0,
            "columns": {"time": "time", "latitude": "latitude", "longitude": "longitude"}}


def _erddap_get(lat, lon):
    return lambda url, timeout: Resp(f"time,latitude,longitude\nUTC,a,b\n2026-11-27T19:30:00Z,{lat},{lon}\n")


def _influx_cfg():
    return {"source": "influx", "url": "http://i.example:8086", "org": "O", "token_env": "T", "max_age_hours": 3.0, "query": "q"}


def _influx_post(lat, lon):
    body = f"#datatype,string,long\n,result,table,_time,latitude,longitude\n,_result,0,2026-11-27T19:40:00Z,{lat},{lon}\n"
    return lambda url, params, headers, json, timeout: Resp(body)


def test_erddap_position_is_wrapped_and_range_checked():
    assert make_position_reader(_erddap_cfg(), get=_erddap_get(-60.5, 200.25))("/x", NOW)[1:] == (-60.5, pytest.approx(-159.75))
    for lat, lon in ((-999, -999), (-95, 10), (-60, 400)):
        with pytest.raises(NoPosition):
            make_position_reader(_erddap_cfg(), get=_erddap_get(lat, lon))("/x", NOW)


def test_erddap_nan_position_is_no_position_not_a_crash():
    for value in ("NaN", "nan", ""):                     # ERDDAP writes a missing value as NaN or an empty cell
        with pytest.raises(NoPosition):
            make_position_reader(_erddap_cfg(), get=_erddap_get(value, value))("/x", NOW)


def test_influx_position_is_wrapped_and_range_checked():
    read = lambda lat, lon: make_position_reader(_influx_cfg(), post=_influx_post(lat, lon), environ={"T": "s"})("/x", NOW)
    assert read(-60.5, 350.0)[1:] == (-60.5, pytest.approx(-10.0))
    for lat, lon in ((-999, -999), (95, 10), ("NaN", "NaN"), ("", "")):
        with pytest.raises(NoPosition):
            read(lat, lon)


def test_fixed_position_is_range_checked_at_read_time_too():
    assert make_position_reader({"source": "fixed", "latitude": -60, "longitude": 200})("/x", NOW)[1:] == (-60.0, pytest.approx(-160.0))
    with pytest.raises(NoPosition):
        make_position_reader({"source": "fixed", "latitude": -95, "longitude": 10})("/x", NOW)
    with pytest.raises(NoPosition):
        make_position_reader({"source": "fixed", "latitude": float("nan"), "longitude": 10})("/x", NOW)


def _fixed_cfg(lat, lon):
    return {"voyage": {"source": "fixed", "id": "V1"}, "position": {"source": "fixed", "latitude": lat, "longitude": lon},
            "output": {"root": "/tmp/v"}, "products": {"argo": {}}}


def test_a_fixed_position_in_the_config_must_be_numbers_in_range():
    load_config(_fixed_cfg(-45, 150))
    load_config(_fixed_cfg(-45.5, 200))
    for lat, lon, text in ((-95, 10, "position.latitude must be a number between -90 and 90"),
                           (-45, 361, "position.longitude must be a number between -360 and 360"),
                           ("south", 10, "position.latitude must be a number between -90 and 90"),
                           (True, 10, "position.latitude must be a number between -90 and 90"),
                           (-45, float("nan"), "position.longitude must be a number between -360 and 360"),
                           (-45, "east", "position.longitude must be a number between -360 and 360")):
        with pytest.raises(ConfigError, match=text):
            load_config(_fixed_cfg(lat, lon))


def test_a_fixed_position_given_as_quoted_numbers_is_accepted_and_still_range_checked():
    # second review M-3: latitude: "-60" worked before the range check and is now accepted again
    c = load_config(_fixed_cfg("-60.5", " 200 "))
    assert make_position_reader(c.position)("/x", NOW)[1:] == (-60.5, pytest.approx(-160.0))
    for lat, lon, text in (("-95", 10, "position.latitude must be a number"), ("90.5", 10, "position.latitude must be a number"),
                           (-45, "361", "position.longitude must be a number"), ("nan", 10, "position.latitude must be a number"),
                           (-45, "inf", "position.longitude must be a number"), ("", 10, "position.latitude must be a number"),
                           (None, 10, "position.latitude"), ([1], 10, "position.latitude must be a number")):
        with pytest.raises(ConfigError, match=text):
            load_config(_fixed_cfg(lat, lon))
