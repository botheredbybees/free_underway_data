"""The tests for the worked example in docs/sops/add-a-source.md. No internet: a stub stands in for the server."""
import datetime as dt
from pathlib import Path

import pytest

from free_underway_data import registry, runner
from free_underway_data.errors import ProductError
from free_underway_data.writer import day_file
from sst_demo import SST_DEMO_COLUMNS, fetch_sst_demo

UTC = dt.timezone.utc
NOW = dt.datetime(2026, 11, 27, 19, 45, tzinfo=UTC)
POS = (dt.datetime(2026, 11, 27, 19, 18, tzinfo=UTC), -43.26912, 147.56167)
ANSWER = ('time,latitude,longitude,sst\nUTC,degrees_north,degrees_east,degree_C\n'
          '2026-11-26T12:00:00Z,-43.27,147.56,15.5\n2026-11-26T12:00:00Z,-43.28,147.57,15.3\n')
NO_VALUE = ('time,latitude,longitude,sst\nUTC,degrees_north,degrees_east,degree_C\n'
            '2026-11-26T12:00:00Z,-43.27,147.56,NaN\n2026-11-26T12:00:00Z,-43.28,147.57,NaN\n')
WRONG_UNITS = ANSWER.replace('degree_C', 'K')


class Answer:
    def __init__(self, text):
        self.text, self.content = text, text.encode()


class StubNet:
    """Stands in for free_underway_data.net.Net: returns one canned answer, or raises what it was given."""

    def __init__(self, answer):
        self.answer, self.urls, self.bytes = answer, [], 0

    def get(self, url):
        self.urls.append(url)
        if isinstance(self.answer, Exception):
            raise self.answer
        return Answer(self.answer)


def test_a_normal_answer_gives_one_row_with_every_column():
    net = StubNet(ANSWER)
    [(sub, columns, row)] = fetch_sst_demo(NOW, POS, net)
    assert sub == 'sst_demo' and columns == SST_DEMO_COLUMNS
    assert row['sst_demo_degC'] == '15.5'                      # the nearest cell to the ship
    assert row['product_valid_time_utc'] == '2026-11-26T12:00:00Z'
    assert row['product_age_days'] == '1.32'
    assert row['box_cells'] == '2'
    assert row['ship_latitude'] == '-43.26912' and row['run_time_utc'] == '2026-11-27T19:45:00Z'
    assert set(columns) <= set(row)
    assert 'erddap.example.org' in net.urls[0] and '%5B' in net.urls[0]      # the brackets are percent-encoded


def test_no_value_is_an_empty_field_never_a_zero():
    [(_sub, _columns, row)] = fetch_sst_demo(NOW, POS, StubNet(NO_VALUE))
    assert row['sst_demo_degC'] == ''
    assert row['box_cells'] == '2' and row['product_valid_time_utc']          # the rest of the row is still there


@pytest.mark.parametrize("answer, message", [
    (WRONG_UNITS, "units are 'K'"),
    ('time,latitude,longitude,sst\nUTC,degrees_north,degrees_east,degree_C\n', "returned no cells"),
    (ProductError("HTTP 404 from the server"), "HTTP 404"),
])
def test_a_source_problem_is_a_product_error(answer, message):
    with pytest.raises(ProductError, match=message):
        fetch_sst_demo(NOW, POS, StubNet(answer))


def test_the_runner_writes_the_row_to_a_day_file_and_reports_an_error_without_stopping(tmp_path, monkeypatch):
    """The fetcher registered the way a real product is: the runner calls it, reports ok or error, and writes the CSV."""
    monkeypatch.setitem(registry.PRODUCTS, 'sst_demo', fetch_sst_demo)
    (tmp_path / 'V1').mkdir()
    position = lambda voyage_dir, now: POS
    good = runner.run(NOW, 'V1', str(tmp_path), ['sst_demo'], {}, net=StubNet(ANSWER), position=position)
    assert good == {'sst_demo': 'ok: 1 row(s)'}
    csv_path = Path(day_file(str(tmp_path / 'V1' / 'satellite_and_argo_data'), 'sst_demo', NOW))      # where FILES says it goes
    assert csv_path.read_text().splitlines()[0].split(',') == SST_DEMO_COLUMNS
    bad = runner.run(NOW, 'V1', str(tmp_path), ['sst_demo'], {}, net=StubNet(WRONG_UNITS), position=position)
    assert bad['sst_demo'].startswith('error: ') and 'units' in bad['sst_demo']
    assert len(csv_path.read_text().splitlines()) == 2                      # the failed run added nothing
