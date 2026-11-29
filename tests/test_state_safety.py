"""The state file: a save that fails is a warning, two runs cannot use one state file at once, and check tests the folder."""
import errno
import fcntl
import os

import pytest

from free_underway_data import cli, registry

from test_cli import LEGACY_CSV, OUT_DIRNAME, fake_products, make_voyage, write_config

nonroot = pytest.mark.skipif(os.geteuid() == 0, reason="root can write to a read-only folder")
RUN = ['run', '--voyage', 'VOYAGE01', '--now', '2026-11-27T19:45:00Z']


def setup_run(tmp_path, monkeypatch, state_file):
    make_voyage(tmp_path, 'VOYAGE01')
    fake_products(monkeypatch, ok=['waves'])
    calls = []
    inner = registry.PRODUCTS['waves']
    registry.PRODUCTS['waves'] = lambda *a, **k: calls.append(1) or inner(*a, **k)
    return write_config(tmp_path, position=LEGACY_CSV, products={'waves': {}}, state_file=str(state_file)), calls


def csv_files(tmp_path):
    return sorted((tmp_path / 'VOYAGE01' / OUT_DIRNAME).rglob('*.csv'))


# --- (1) a state file that cannot be saved ------------------------------------------------------------------------

@nonroot
def test_a_state_file_that_cannot_be_saved_exits_1_after_the_rows_are_written(tmp_path, monkeypatch, capsys):
    ro = tmp_path / 'ro'
    ro.mkdir()
    state_file = ro / 'sub' / 'state.json'
    cfg, _ = setup_run(tmp_path, monkeypatch, state_file)
    ro.chmod(0o555)
    try:
        rc = cli.main(RUN + ['--config', cfg])
    finally:
        ro.chmod(0o755)
    out = capsys.readouterr().out
    assert rc == 1 and "Traceback" not in out                  # cron and the health check must see it
    assert (f"warning: could not save the state file {state_file}: Permission denied; the CSV files were written; "
            "the next run may list Argo profiles and drifters again") in out
    assert len(csv_files(tmp_path)) == 1 and not state_file.exists()      # the rows are already written


def test_a_save_that_fails_with_a_full_disk_is_the_same_warning_and_exit_1(tmp_path, monkeypatch, capsys):
    cfg, _ = setup_run(tmp_path, monkeypatch, tmp_path / 'state.json')

    def full(path, state):
        raise OSError(28, 'No space left on device', path)
    monkeypatch.setattr(cli, 'save_state', full)
    assert cli.main(RUN + ['--config', cfg]) == 1
    out = capsys.readouterr().out
    assert f"warning: could not save the state file {tmp_path / 'state.json'}: No space left on device; the CSV files were written; the next run may" in out
    assert "waves ok: 1 row(s)" in out and len(csv_files(tmp_path)) == 1


def test_the_exit_code_is_still_1_when_nothing_worked_and_the_state_could_not_be_saved(tmp_path, monkeypatch, capsys):
    make_voyage(tmp_path, 'VOYAGE01')
    fake_products(monkeypatch, bad=['waves'])
    cfg = write_config(tmp_path, position=LEGACY_CSV, products={'waves': {}}, state_file=str(tmp_path / 'state.json'))
    monkeypatch.setattr(cli, 'save_state', lambda p, s: (_ for _ in ()).throw(PermissionError(13, 'Permission denied', p)))
    assert cli.main(RUN + ['--config', cfg]) == 1
    out = capsys.readouterr().out
    assert "warning: could not save the state file" in out and "the CSV files were written" not in out    # nothing was written


def test_a_dry_run_never_saves_the_state_so_a_read_only_state_folder_does_not_matter(tmp_path, monkeypatch, capsys):
    cfg, _ = setup_run(tmp_path, monkeypatch, tmp_path / 'state.json')
    monkeypatch.setattr(cli, 'save_state', lambda p, s: (_ for _ in ()).throw(AssertionError('saved')))
    assert cli.main(RUN + ['--config', cfg, '--dry-run']) == 0
    assert "could not save" not in capsys.readouterr().out


# --- (2) one run at a time per state file ---------------------------------------------------------------------------

def hold(path, how=fcntl.LOCK_EX):
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    fcntl.flock(fd, how | fcntl.LOCK_NB)
    return fd


def test_a_second_run_on_the_same_state_file_does_nothing_and_exits_0(tmp_path, monkeypatch, capsys):
    state_file = tmp_path / 'st' / 'state.json'
    cfg, calls = setup_run(tmp_path, monkeypatch, state_file)
    (tmp_path / 'st').mkdir()
    fd = hold(str(state_file) + '.lock')
    try:
        assert cli.main(RUN + ['--config', cfg]) == 0
    finally:
        os.close(fd)
    out = capsys.readouterr().out
    assert f"free-underway-data: another run is already using {state_file}; nothing done" in out
    assert calls == [] and csv_files(tmp_path) == [] and not state_file.exists()


def test_the_lock_is_exclusive_a_shared_lock_held_elsewhere_also_stops_the_run(tmp_path, monkeypatch, capsys):
    state_file = tmp_path / 'state.json'
    cfg, calls = setup_run(tmp_path, monkeypatch, state_file)
    fd = hold(str(state_file) + '.lock', fcntl.LOCK_SH)
    try:
        assert cli.main(RUN + ['--config', cfg]) == 0
    finally:
        os.close(fd)
    assert "another run is already using" in capsys.readouterr().out and calls == []


def test_the_lock_is_released_at_the_end_of_a_run_and_made_in_a_new_folder(tmp_path, monkeypatch, capsys):
    state_file = tmp_path / 'new' / 'folder' / 'state.json'
    cfg, calls = setup_run(tmp_path, monkeypatch, state_file)
    assert cli.main(RUN + ['--config', cfg]) == 0 and cli.main(RUN + ['--config', cfg]) == 0
    assert len(calls) == 2 and "another run" not in capsys.readouterr().out
    fd = hold(str(state_file) + '.lock')                     # free again
    os.close(fd)


def test_the_lock_is_released_when_a_run_ends_in_an_error(tmp_path, monkeypatch, capsys):
    state_file = tmp_path / 'state.json'
    cfg, _ = setup_run(tmp_path, monkeypatch, state_file)
    late = ['run', '--voyage', 'VOYAGE01', '--now', '2026-11-28T09:00:00Z', '--config', cfg]   # stale position: exit 1
    assert cli.main(late) == 1
    os.close(hold(str(state_file) + '.lock'))


@pytest.mark.parametrize('code', [errno.ENOLCK, errno.EOPNOTSUPP])
def test_a_filesystem_that_cannot_lock_runs_without_a_lock_and_says_so(tmp_path, monkeypatch, capsys, code):
    state_file = tmp_path / 'state.json'
    cfg, calls = setup_run(tmp_path, monkeypatch, state_file)

    def no_locks(fd, how):
        raise OSError(code, os.strerror(code))
    monkeypatch.setattr(fcntl, 'flock', no_locks)
    assert cli.main(RUN + ['--config', cfg]) == 0
    out = capsys.readouterr().out
    assert "Traceback" not in out and "another run is already using" not in out
    assert out.count("warning: could not lock ") == 1
    assert (f"warning: could not lock {state_file}.lock ({os.strerror(code)}); runs that overlap could repeat Argo rows") in out
    assert len(calls) == 1 and len(csv_files(tmp_path)) == 1 and state_file.exists()      # the run went ahead and saved


def test_a_cifs_mount_that_answers_permission_denied_for_a_held_lock_counts_as_held(tmp_path, monkeypatch, capsys):
    """Seen on a ship computer (a CIFS file share, vers=3.1.1): a second flock(LOCK_NB) on a lock another process holds fails with
    EACCES, not EAGAIN. It must stop the run like any held lock, not be taken for a filesystem that cannot lock."""
    state_file = tmp_path / 'state.json'
    cfg, calls = setup_run(tmp_path, monkeypatch, state_file)

    def held_on_cifs(fd, how):
        raise PermissionError(errno.EACCES, os.strerror(errno.EACCES))
    monkeypatch.setattr(fcntl, 'flock', held_on_cifs)
    assert cli.main(RUN + ['--config', cfg]) == 0
    out = capsys.readouterr().out
    assert f"another run is already using {state_file}; nothing done" in out
    assert "could not lock" not in out and calls == [] and not state_file.exists()


def test_a_dry_run_does_not_take_the_lock(tmp_path, monkeypatch, capsys):
    state_file = tmp_path / 'state.json'
    cfg, calls = setup_run(tmp_path, monkeypatch, state_file)
    fd = hold(str(state_file) + '.lock')
    try:
        assert cli.main(RUN + ['--config', cfg, '--dry-run']) == 0
    finally:
        os.close(fd)
    assert len(calls) == 1 and "another run" not in capsys.readouterr().out


def test_two_state_files_do_not_block_each_other(tmp_path, monkeypatch, capsys):
    cfg, calls = setup_run(tmp_path, monkeypatch, tmp_path / 'a.json')
    fd = hold(str(tmp_path / 'b.json') + '.lock')
    try:
        assert cli.main(RUN + ['--config', cfg]) == 0
    finally:
        os.close(fd)
    assert len(calls) == 1


# --- (3) check tests the state folder --------------------------------------------------------------------------------

def check_setup(tmp_path, monkeypatch, state_file):
    monkeypatch.setattr(cli, "probe_sources", lambda names: {n: "ok" for n in names})
    (tmp_path / "TEST01").mkdir()
    return write_config(tmp_path, products={"waves": {}}, state_file=str(state_file))


def test_check_says_the_state_folder_is_writable(tmp_path, monkeypatch, capsys):
    state_file = tmp_path / 'not' / 'made' / 'yet' / 'state.json'
    cfg = check_setup(tmp_path, monkeypatch, state_file)
    assert cli.main(['check', '--config', cfg]) == 0
    assert f"state file {state_file}: its folder is writable\n" in capsys.readouterr().out
    assert not (tmp_path / 'not').exists()                                  # check changes nothing


@nonroot
def test_check_says_the_state_folder_is_not_writable_and_exits_1(tmp_path, monkeypatch, capsys):
    ro = tmp_path / 'ro'
    ro.mkdir()
    state_file = ro / 'state.json'
    cfg = check_setup(tmp_path, monkeypatch, state_file)
    ro.chmod(0o555)
    try:
        assert cli.main(['check', '--config', cfg]) == 1
    finally:
        ro.chmod(0o755)
    assert f"state file {state_file}: its folder is NOT writable" in capsys.readouterr().out
