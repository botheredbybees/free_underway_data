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
