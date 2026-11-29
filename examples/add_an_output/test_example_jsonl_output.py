"""The tests for the worked example in docs/sops/add-an-output.md. No internet and no real ship: a few CSV rows in a temporary folder."""
import datetime as dt
import json
from types import SimpleNamespace

from free_underway_data.writer import append_rows, day_file
from jsonl_output import build_after_run, json_line, write_day

NOW = dt.datetime(2026, 11, 27, 19, 45, tzinfo=dt.timezone.utc)
COLUMNS = ['run_time_utc', 'sst_degC', 'source']


def make_cfg(tmp_path):
    (tmp_path / 'V1').mkdir()
    return SimpleNamespace(output={'root': str(tmp_path), 'folder': 'satellite_and_argo_data'})


def write_csv(tmp_path, rows, sub='sst_mur'):
    folder = str(tmp_path / 'V1' / 'satellite_and_argo_data')
    path = day_file(folder, sub, NOW)
    append_rows(path, COLUMNS, rows)
    return folder, path


def test_one_object_per_row_and_an_empty_field_is_null():
    assert json.loads(json_line({'run_time_utc': 'r', 'sst_degC': '', 'source': 's'})) == {'run_time_utc': 'r', 'sst_degC': None, 'source': 's'}
    assert json.loads(json_line({'sst_degC': '0'})) == {'sst_degC': '0'}                # a real zero is not an empty field


def test_the_file_has_one_line_per_csv_row_and_the_csv_is_not_changed(tmp_path):
    cfg = make_cfg(tmp_path)
    folder, csv_path = write_csv(tmp_path, [{'run_time_utc': 'a', 'sst_degC': '1.5', 'source': 's'},
                                            {'run_time_utc': 'b', 'sst_degC': '', 'source': 's'}])
    before = open(csv_path, 'rb').read()
    assert build_after_run(cfg, 'V1', ['sst_mur'], NOW) == 'ok: 1 file(s)'
    lines = open(f'{folder}/jsonl/sst_mur_2026-11-27.jsonl').read().splitlines()
    assert [json.loads(x)['sst_degC'] for x in lines] == ['1.5', None]
    assert open(csv_path, 'rb').read() == before


def test_running_again_gives_the_same_file_not_a_longer_one(tmp_path):
    cfg = make_cfg(tmp_path)
    folder, _ = write_csv(tmp_path, [{'run_time_utc': 'a', 'sst_degC': '1', 'source': 's'}])
    build_after_run(cfg, 'V1', ['sst_mur'], NOW)
    first = open(f'{folder}/jsonl/sst_mur_2026-11-27.jsonl').read()
    build_after_run(cfg, 'V1', ['sst_mur'], NOW)
    assert open(f'{folder}/jsonl/sst_mur_2026-11-27.jsonl').read() == first


def test_a_half_written_csv_line_is_left_out_not_sent_on(tmp_path):
    cfg = make_cfg(tmp_path)
    folder, csv_path = write_csv(tmp_path, [{'run_time_utc': 'a', 'sst_degC': '1', 'source': 's'}])
    with open(csv_path, 'a') as f:
        f.write('b,2')                                  # cut off: two cells where the header has three
    write_day(folder, 'sst_mur', NOW)
    assert len(open(f'{folder}/jsonl/sst_mur_2026-11-27.jsonl').read().splitlines()) == 1


def test_only_the_named_products_are_written_and_a_product_without_a_csv_gives_no_file(tmp_path):
    cfg = make_cfg(tmp_path)
    folder, _ = write_csv(tmp_path, [{'run_time_utc': 'a', 'sst_degC': '1', 'source': 's'}])
    assert build_after_run(cfg, 'V1', ['waves'], NOW) == 'ok: 0 file(s)'
    assert build_after_run(cfg, 'V1', ['sst_mur', 'sea_ice'], NOW) == 'ok: 1 file(s)'


def test_a_failure_is_reported_as_text_and_never_raised(tmp_path):
    cfg = make_cfg(tmp_path)
    folder, _ = write_csv(tmp_path, [{'run_time_utc': 'a', 'sst_degC': '1', 'source': 's'}])
    open(f'{folder}/jsonl', 'w').close()               # a file where the folder should be
    result = build_after_run(cfg, 'V1', ['sst_mur'], NOW)
    assert result.startswith('error: ') and not result.startswith('ok')
    assert build_after_run(SimpleNamespace(output={}), 'V1', ['sst_mur'], NOW).startswith('error: KeyError')
