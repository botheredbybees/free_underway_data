"""An output folder the user cannot write is a clean one-line error, not a traceback."""
import os

import pytest

from free_underway_data import cli, registry, runner

from test_cli import LEGACY_CSV, OUT_DIRNAME, fake_products, make_voyage, write_config

pytestmark = pytest.mark.skipif(os.geteuid() == 0, reason="root can write to a read-only folder")
RUN = ['run', '--voyage', '202627VSATS', '--now', '2026-11-27T19:45:00Z']


@pytest.fixture
def readonly_voyage(tmp_path, monkeypatch):
    vdir = make_voyage(tmp_path, '202627VSATS')
    fake_products(monkeypatch, ok=['waves'])
    cfg = write_config(tmp_path, position=LEGACY_CSV, products={'waves': {}})
    vdir.chmod(0o555)                          # read-only BEFORE the sidecar folder exists
    yield vdir, cfg
    vdir.chmod(0o755)


def test_a_real_run_in_a_read_only_voyage_folder_says_nothing_written_and_exits_1(readonly_voyage, capsys):
    vdir, cfg = readonly_voyage
    assert cli.main(RUN + ['--config', cfg]) == 1
    out = capsys.readouterr().out
    assert f"free-underway-data: nothing written: cannot write to {vdir / OUT_DIRNAME}: Permission denied" in out
    assert "Traceback" not in out
    assert not (vdir / OUT_DIRNAME).exists()


def test_a_dry_run_warns_and_still_exits_0(readonly_voyage, capsys):
    vdir, cfg = readonly_voyage
    assert cli.main(RUN + ['--config', cfg, '--dry-run']) == 0
    out = capsys.readouterr().out
    assert f"warning: cannot write to {vdir / OUT_DIRNAME}: Permission denied" in out
    assert "waves ok: 1 row(s)" in out


def test_a_write_that_fails_part_way_is_the_same_clean_error(tmp_path, monkeypatch, capsys):
    make_voyage(tmp_path, '202627VSATS')
    fake_products(monkeypatch, ok=['waves'])
    cfg = write_config(tmp_path, position=LEGACY_CSV, products={'waves': {}})

    def full_disk(path, columns, rows):
        raise OSError(28, 'No space left on device', path)
    monkeypatch.setattr(runner, 'append_rows', full_disk)
    assert cli.main(RUN + ['--config', cfg]) == 1
    out = capsys.readouterr().out
    assert "free-underway-data: nothing written: cannot write to " in out and "No space left on device" in out and "Traceback" not in out
    assert not (tmp_path / "state.json").exists()                  # a failed run does not move the state on


def check_config(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "probe_sources", lambda names: {n: "ok" for n in names})
    vdir = tmp_path / "TEST01"
    vdir.mkdir()
    return vdir, write_config(tmp_path, products={"waves": {}})        # a fixed position: nothing else is wrong


def test_check_says_the_voyage_folder_is_not_writable(tmp_path, monkeypatch, capsys):
    vdir, cfg = check_config(tmp_path, monkeypatch)
    vdir.chmod(0o555)
    try:
        assert cli.main(['check', '--config', cfg]) == 1
    finally:
        vdir.chmod(0o755)
    assert f"voyage folder {vdir}: exists but is NOT writable" in capsys.readouterr().out


def test_check_is_quiet_about_a_writable_folder(tmp_path, monkeypatch, capsys):
    vdir, cfg = check_config(tmp_path, monkeypatch)
    assert cli.main(['check', '--config', cfg]) == 0
    assert f"voyage folder {vdir}: exists\n" in capsys.readouterr().out
