"""The command line, ported from the satellite and Argo sidecar tests. Fakes only: no network."""
import datetime as dt
from pathlib import Path

import requests
import yaml

from free_underway_data import cli, registry, runner
from free_underway_data.errors import ProductError
from free_underway_data.sinks import influx as si
from free_underway_data.sources.argo import ARGO_COLUMNS
from free_underway_data.sources.bremen import SEA_ICE_COLUMNS
from free_underway_data.writer import append_rows, day_file

LEGACY_CSV = {"source": "csv", "path": "{voyage_dir}/underwaymerger/uwy_data_1min_resolution.csv",
              "columns": {"time": "_time", "latitude": "latitude-[deg]", "longitude": "longitude-[deg]"},
              "time_format": "%Y-%m-%d %H:%M", "max_age_hours": 3.0}
OUT_DIRNAME = "satellite_and_argo_data"

UTC = dt.timezone.utc


def write_position_csv(path, rows, header='_time,latitude_1-[x],latitude-[deg],longitude-[deg],other'):
    path.write_text(header + '\n' + '\n'.join(rows) + '\n')
    return path


def make_voyage(tmp_path, voyage='VOYAGE01'):
    vdir = tmp_path / voyage
    (vdir / 'underwaymerger').mkdir(parents=True)
    write_position_csv(vdir / 'underwaymerger' / 'uwy_data_1min_resolution.csv',
                       ['2026-11-27 19:18,1,-43.26912,147.56167,x'])
    return vdir


def fake_products(monkeypatch, ok=None, bad=None):
    table = {}
    for name in ok or []:
        table[name] = lambda now, pos, net, _n=name, **k: [(_n, ['run_time_utc', 'v'], {'run_time_utc': 'r', 'v': '1'})]

    def broken(now, pos, net, **k):
        raise ProductError('source down')

    def crashing(now, pos, net, **k):
        raise KeyError('bug')

    for name in bad or []:
        table[name] = broken
    table['crash'] = crashing
    monkeypatch.setattr(registry, 'PRODUCTS', table)


def write_config(tmp_path, **over):
    """A config file for the tests: fixed voyage, fixed position, one product, output and state under tmp_path."""
    cfg = {"voyage": {"source": "fixed", "id": "TEST01"},
           "position": {"source": "fixed", "latitude": -45.0, "longitude": 150.0},
           "output": {"root": str(tmp_path)},
           "products": {"sst_mur": {}},
           "state_file": str(tmp_path / "state.json"), "cache_dir": str(tmp_path / "cache")}
    cfg.update(over)
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(cfg))
    return str(path)


class JsonResp:
    def __init__(self, text, status=200):
        self.text, self.status_code = text, status

    def json(self):
        import json
        return json.loads(self.text)

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f'HTTP {self.status_code}')


def test_main_exit_codes(tmp_path, monkeypatch, capsys):
    make_voyage(tmp_path)
    state_file = str(tmp_path / 'state.json')
    cfg = write_config(tmp_path, position=LEGACY_CSV, products={'waves': {}, 'sea_ice': {}})
    common = ['run', '--config', cfg, '--voyage', 'VOYAGE01', '--now', '2026-11-27T19:45:00Z']
    fake_products(monkeypatch, ok=['waves'], bad=['sea_ice'])
    assert cli.main(common + ['--products', 'waves,sea_ice']) == 0          # one product worked: the job is fine
    assert cli.main(common + ['--products', 'sea_ice']) == 1                # nothing worked
    assert Path(state_file).exists()
    out = capsys.readouterr().out
    assert 'waves ok: 1 row(s)' in out and 'sea_ice error: source down' in out
    assert cli.main(['run', '--config', cfg, '--voyage', 'NOPE', '--products', 'waves']) == 0   # no such voyage folder yet: nothing to do
    assert 'nothing to do yet' in capsys.readouterr().out
    late = ['run', '--config', cfg, '--voyage', 'VOYAGE01', '--products', 'waves', '--now', '2026-11-28T09:00:00Z']
    assert cli.main(late) == 1                                                  # the position file is stale: a real fault
    assert cli.main(common + ['--products', 'not_a_product']) == 2


def test_main_dry_run_does_not_save_state(tmp_path, monkeypatch):
    make_voyage(tmp_path)
    state_file = tmp_path / 'state.json'
    fake_products(monkeypatch, ok=['waves'])
    cfg = write_config(tmp_path, position=LEGACY_CSV, products={'waves': {}})
    rc = cli.main(['run', '--config', cfg, '--voyage', 'VOYAGE01', '--products', 'waves', '--dry-run',
                   '--now', '2026-11-27T19:45:00Z'])
    assert rc == 0 and not state_file.exists()


def test_skip_voyages_does_nothing_for_the_listed_voyage_and_starts_for_the_next(tmp_path, monkeypatch, capsys):
    make_voyage(tmp_path, '123456789')
    make_voyage(tmp_path, 'VOYAGE01')
    fake_products(monkeypatch, ok=['waves'])
    cfg = write_config(tmp_path, position=LEGACY_CSV, products={'waves': {}}, skip_voyages=['123456789'],
                       state_file=str(tmp_path / 's.json'))
    base = ['--config', cfg, '--products', 'waves', '--now', '2026-11-27T19:45:00Z']
    assert cli.main(['run', '--voyage', '123456789'] + base) == 0
    assert 'is skipped' in capsys.readouterr().out
    assert not (tmp_path / '123456789' / OUT_DIRNAME).exists() and not (tmp_path / 's.json').exists()
    assert cli.main(['run', '--voyage', 'VOYAGE01'] + base) == 0
    assert (tmp_path / 'VOYAGE01' / OUT_DIRNAME / 'copernicus_marine' / 'waves' / 'waves_2026-11-27.csv').exists()


def test_a_new_voyage_without_a_position_file_yet_is_not_a_failure(tmp_path, monkeypatch, capsys):
    (tmp_path / 'VOYAGE01').mkdir()
    fake_products(monkeypatch, ok=['waves'])
    cfg = write_config(tmp_path, position=LEGACY_CSV, products={'waves': {}}, state_file=str(tmp_path / 's.json'))
    rc = cli.main(['run', '--config', cfg, '--voyage', 'VOYAGE01', '--products', 'waves', '--now', '2026-11-27T19:45:00Z'])
    assert rc == 0 and 'nothing to do yet' in capsys.readouterr().out
    assert list((tmp_path / 'VOYAGE01').iterdir()) == []


def test_main_fails_loudly_when_openvdm_gives_no_voyage(tmp_path, monkeypatch, capsys):
    asked = []
    monkeypatch.setattr(requests, 'get', lambda url, timeout: asked.append(url) or JsonResp('<html>maintenance</html>'))
    cfg = write_config(tmp_path, voyage={'source': 'openvdm', 'url': 'http://openvdm.example/getCruiseID'},
                       products={'waves': {}}, state_file=str(tmp_path / 's.json'))
    rc = cli.main(['run', '--config', cfg, '--products', 'waves'])
    assert rc == 1 and 'nothing written' in capsys.readouterr().out
    assert asked == ['http://openvdm.example/getCruiseID']      # the stub was really used: an unreachable host would also exit 1


def parse(line):
    """measurement, {tags}, {fields as text}, ns from a line (our values never contain a space outside a quoted string)."""
    head, rest = line.split(' ', 1)
    fields_text, ns = rest.rsplit(' ', 1)
    measurement, *tag_items = head.split(',')
    tags = dict(t.split('=', 1) for t in tag_items)
    fields = {}
    for part in fields_text.split(','):
        k, v = part.split('=', 1)
        fields[k] = v
    return measurement, tags, fields, int(ns)


SEA_ICE = {'run_time_utc': '2026-11-27T23:24:02Z', 'ship_time_utc': '2026-11-27T23:20:00Z', 'ship_latitude': '-42.88302',
           'ship_longitude': '147.34356', 'product_valid_date': '2026-11-26', 'product_age_days': '1.98',
           'sea_ice_concentration_pct': '', 'sea_ice_concentration_3x3_mean_pct': '', 'ice_edge_distance_km': '2249.9',
           'source': 'Bremen AMSR2 3.125 km v5.4'}


ARGO = {'first_seen_utc': '2026-11-27T23:24:02Z', 'platform_number': '5905558', 'cycle_number': '104',
        'profile_time_utc': '2026-11-26T13:37:20Z', 'profile_age_days': '1.41', 'profile_latitude': '-44.13213',
        'profile_longitude': '148.56506', 'distance_km': '170.3', 'platform_type': 'ARVOR', 'wmo_inst_type': '844',
        'data_mode': 'A', 'pres_dbar': '0.3', 'temp_degC': '15.718', 'temp_qc': '1', 'psal_psu': '34.968', 'psal_qc': '1'}


class FakeInflux:
    def __init__(self, fail=None):
        self.lines, self.fail = [], fail

    def write(self, lines):
        if self.fail:
            raise si.InfluxError(self.fail)
        self.lines.extend(lines)
        return len(lines)


def waves_product(now, pos, net, **k):
    row = dict(SEA_ICE, sig_wave_height_m='1.2', mean_wave_direction_from_deg='159', product_valid_time_utc='2026-11-27T18:00:00Z')
    return [('waves', ['ship_time_utc', 'sig_wave_height_m'], row)]


def test_main_exit_code_ignores_influx_and_influx_off_skips_it(tmp_path, monkeypatch, capsys):
    make_voyage(tmp_path, 'VOYAGE01')
    monkeypatch.setattr(registry, 'PRODUCTS', {'waves': waves_product})
    on = {'enabled': True, 'url': 'http://influx.example:8086', 'org': 'O'}
    common = ['run', '--voyage', 'VOYAGE01', '--products', 'waves', '--now', '2026-11-27T19:45:00Z']
    cfg = write_config(tmp_path, position=LEGACY_CSV, products={'waves': {}}, output={'root': str(tmp_path), 'influx': on})
    monkeypatch.setattr(si, 'from_config', lambda c: FakeInflux(fail='down'))
    assert cli.main(common + ['--config', cfg]) == 0 and 'influx error: down' in capsys.readouterr().out
    off = write_config(tmp_path, position=LEGACY_CSV, products={'waves': {}})          # influx not enabled: no writer, no influx result
    monkeypatch.undo()
    monkeypatch.setattr(registry, 'PRODUCTS', {'waves': waves_product})
    assert cli.main(common + ['--config', off]) == 0 and 'influx' not in capsys.readouterr().out


def test_backfill_sends_the_existing_csv_rows(tmp_path, monkeypatch, capsys):
    vdir = make_voyage(tmp_path, 'VOYAGE01')
    folder = str(vdir / OUT_DIRNAME)
    NOW = dt.datetime(2026, 11, 27, 23, 25, tzinfo=UTC)
    append_rows(day_file(folder, 'sea_ice', NOW), SEA_ICE_COLUMNS, [SEA_ICE])
    append_rows(day_file(folder, 'argo', NOW), ARGO_COLUMNS, [ARGO])
    (vdir / OUT_DIRNAME / 'argo' / 'argo_profiles_nearby_notadate.csv').write_text('x\n')      # ignored
    (vdir / OUT_DIRNAME / 'README.txt').write_text('x')
    lines = si.backfill_lines(folder, 'VOYAGE01', registry.FILES)
    assert sorted(parse(l)[0] for l in lines) == ['argo_profiles', 'sea_ice']
    influx = FakeInflux()
    monkeypatch.setattr(si, 'from_config', lambda c: influx)
    cfg = write_config(tmp_path)
    rc = cli.main(['backfill', '--config', cfg, '--voyage', 'VOYAGE01'])
    assert rc == 0 and len(influx.lines) == 2 and '2 point(s)' in capsys.readouterr().out


def test_backfill_without_a_token_fails_but_a_dry_run_does_not(tmp_path, monkeypatch, capsys):
    make_voyage(tmp_path, 'VOYAGE01')
    monkeypatch.setattr(si, 'from_config', lambda c: None)
    on = {'enabled': True, 'url': 'http://influx.example:8086', 'org': 'O'}
    args = ['backfill', '--config', write_config(tmp_path, output={'root': str(tmp_path), 'influx': on}), '--voyage', 'VOYAGE01']
    assert cli.main(args) == 1 and 'INFLUX_TOKEN' in capsys.readouterr().out
    assert cli.main(args + ['--dry-run']) == 0


def test_a_bad_config_is_exit_2_and_names_the_problem(tmp_path, capsys):
    p = tmp_path / "bad.yaml"
    p.write_text("voyage: {source: openvdm}\nproducts: {sea_cucumber: {}}\n")
    assert cli.main(["run", "--config", str(p)]) == 2
    out = capsys.readouterr().out
    assert "configuration error" in out and "voyage.url" in out and "sea_cucumber" in out


def test_check_reads_the_position_and_writes_nothing(tmp_path, monkeypatch, capsys):
    cfg = write_config(tmp_path)                       # position fixed, voyage fixed, one product
    monkeypatch.setattr(cli, "probe_sources", lambda names: {n: "ok" for n in names})
    assert cli.main(["check", "--config", cfg]) == 0
    out = capsys.readouterr().out
    assert "voyage TEST01" in out and "position" in out
    assert not list(tmp_path.rglob("*.csv"))


def test_check_reports_a_missing_copernicus_account(tmp_path, monkeypatch, capsys):
    cfg = write_config(tmp_path, products={"waves": {}})
    monkeypatch.delenv("COPERNICUSMARINE_SERVICE_USERNAME", raising=False)
    monkeypatch.setattr(cli, "probe_sources", lambda names: {n: "ok" for n in names})
    assert cli.main(["check", "--config", cfg]) == 0
    assert "COPERNICUSMARINE_SERVICE_USERNAME" in capsys.readouterr().out


def _fake_toolbox(monkeypatch, login):
    import sys
    import types
    fake = types.ModuleType("copernicusmarine")
    fake.login = login
    monkeypatch.setitem(sys.modules, "copernicusmarine", fake)


def _check_with_account(tmp_path, monkeypatch, capsys, login):
    cfg = write_config(tmp_path, products={"waves": {}})
    monkeypatch.setenv("COPERNICUSMARINE_SERVICE_USERNAME", "someone")
    monkeypatch.setenv("COPERNICUSMARINE_SERVICE_PASSWORD", "secret-word")
    monkeypatch.setattr(cli, "probe_sources", lambda names: {n: "ok" for n in names})
    _fake_toolbox(monkeypatch, login)
    status = cli.main(["check", "--config", cfg])
    return status, capsys.readouterr().out


def test_check_says_when_copernicus_accepts_the_account(tmp_path, monkeypatch, capsys):
    seen = {}

    def login(**kw):
        seen.update(kw)
        return True
    status, out = _check_with_account(tmp_path, monkeypatch, capsys, login)
    assert status == 0 and "copernicus: account accepted" in out
    assert seen["check_credentials_valid"] is True       # the toolbox only checks: it stores no login file
    assert "secret-word" not in out


def test_check_says_when_copernicus_refuses_the_account(tmp_path, monkeypatch, capsys):
    status, out = _check_with_account(tmp_path, monkeypatch, capsys, lambda **kw: False)
    assert "copernicus: the account was REFUSED" in out and "secret-word" not in out


def test_check_does_not_call_a_network_failure_a_refused_account(tmp_path, monkeypatch, capsys):
    def login(**kw):
        raise OSError("network is unreachable")
    status, out = _check_with_account(tmp_path, monkeypatch, capsys, login)
    assert status == 0 and "could not check the account (OSError" in out and "REFUSED" not in out


def test_check_asks_nothing_of_copernicus_when_no_product_needs_the_account(tmp_path, monkeypatch, capsys):
    cfg = write_config(tmp_path)                          # one product that needs no account
    monkeypatch.setattr(cli, "probe_sources", lambda names: {n: "ok" for n in names})

    def login(**kw):
        raise AssertionError("must not be called")
    _fake_toolbox(monkeypatch, login)
    assert cli.main(["check", "--config", cfg]) == 0
    assert "copernicus" not in capsys.readouterr().out


def test_a_bad_voyage_or_time_argument_is_exit_2_and_never_touches_the_disk(tmp_path, capsys):
    cfg = write_config(tmp_path)
    assert cli.main(["run", "--config", cfg, "--voyage", "../escape"]) == 2
    assert "not a voyage ID" in capsys.readouterr().out
    assert cli.main(["run", "--config", cfg, "--now", "yesterday"]) == 2
    assert "--now must look like" in capsys.readouterr().out
    assert not list(tmp_path.rglob("*.csv")) and not (tmp_path.parent / "escape").exists()


def test_products_option_limits_the_run(tmp_path, monkeypatch, capsys):
    cfg = write_config(tmp_path, products={"sst_mur": {}, "waves": {}})
    ran = []
    monkeypatch.setattr(runner, "run", lambda now, voyage, root, products, state, **k: ran.append(products) or {p: "ok: 1 row(s)" for p in products})
    cli.main(["run", "--config", cfg, "--products", "waves"])
    assert ran == [["waves"]]


def test_a_missing_config_file_is_exit_2_with_a_message(tmp_path, capsys):
    assert cli.main(["run", "--config", str(tmp_path / "nope.yaml")]) == 2
    out = capsys.readouterr().out
    assert "configuration error" in out and "nope.yaml" in out and "Traceback" not in out


def test_the_backfill_message_names_what_is_wrong(tmp_path, monkeypatch, capsys):
    make_voyage(tmp_path, 'VOYAGE01')
    monkeypatch.delenv('MY_TOKEN', raising=False)
    off = write_config(tmp_path)
    assert cli.main(['backfill', '--config', off, '--voyage', 'VOYAGE01']) == 1
    assert 'output.influx.enabled' in capsys.readouterr().out
    on = {'enabled': True, 'url': 'http://influx.example:8086', 'org': 'O', 'token_env': 'MY_TOKEN'}
    cfg = write_config(tmp_path, output={'root': str(tmp_path), 'influx': on})
    assert cli.main(['backfill', '--config', cfg, '--voyage', 'VOYAGE01']) == 1
    assert 'MY_TOKEN is not set' in capsys.readouterr().out


def test_run_says_so_when_influx_is_on_but_its_token_variable_is_empty(tmp_path, monkeypatch, capsys):
    make_voyage(tmp_path, 'VOYAGE01')
    monkeypatch.setattr(registry, 'PRODUCTS', {'waves': waves_product})
    on = {'enabled': True, 'url': 'http://influx.example:8086', 'org': 'O', 'token_env': 'MY_TOKEN'}
    cfg = write_config(tmp_path, position=LEGACY_CSV, products={'waves': {}}, output={'root': str(tmp_path), 'influx': on})
    common = ['run', '--config', cfg, '--voyage', 'VOYAGE01', '--now', '2026-11-27T19:45:00Z']
    for value in (None, ''):
        if value is None:
            monkeypatch.delenv('MY_TOKEN', raising=False)
        else:
            monkeypatch.setenv('MY_TOKEN', value)
        assert cli.main(common + ['--dry-run']) == 0                      # the exit code does not change
        out = capsys.readouterr().out
        assert 'influx skipped: the token variable MY_TOKEN is not set' in out
        assert out.index('waves ok') < out.index('influx skipped')
    monkeypatch.setenv('MY_TOKEN', 'x')
    monkeypatch.setattr(si, 'from_config', lambda c: FakeInflux())
    assert cli.main(common) == 0 and 'skipped' not in capsys.readouterr().out


def test_a_skipped_influx_is_not_counted_as_a_product_result(tmp_path, monkeypatch, capsys):
    make_voyage(tmp_path, 'VOYAGE01')
    fake_products(monkeypatch, bad=['waves'])
    monkeypatch.delenv('MY_TOKEN', raising=False)
    on = {'enabled': True, 'url': 'http://influx.example:8086', 'org': 'O', 'token_env': 'MY_TOKEN'}
    cfg = write_config(tmp_path, position=LEGACY_CSV, products={'waves': {}}, output={'root': str(tmp_path), 'influx': on})
    assert cli.main(['run', '--config', cfg, '--voyage', 'VOYAGE01', '--now', '2026-11-27T19:45:00Z']) == 1
    assert 'influx skipped' in capsys.readouterr().out


def test_check_names_an_unset_influx_token_variable(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv('MY_TOKEN', raising=False)
    monkeypatch.setattr(cli, "probe_sources", lambda names: {n: "ok" for n in names})
    on = {'enabled': True, 'url': 'http://influx.example:8086', 'org': 'O', 'token_env': 'MY_TOKEN'}
    cfg = write_config(tmp_path, output={'root': str(tmp_path), 'influx': on})
    cli.main(["check", "--config", cfg])
    assert "influx: the token variable MY_TOKEN is not set (output.influx.token_env)" in capsys.readouterr().out
    monkeypatch.setenv('MY_TOKEN', 'x')
    cli.main(["check", "--config", cfg])
    assert "influx:" not in capsys.readouterr().out
    cli.main(["check", "--config", write_config(tmp_path)])               # influx off: nothing to say
    assert "influx:" not in capsys.readouterr().out


def test_the_summary_line_warns_once_per_redirect_to_another_host(tmp_path, monkeypatch, capsys):
    make_voyage(tmp_path)

    class Moved:
        status_code, text, content = 200, 'ok', b'ok'
        url = 'https://new.example/erddap/x.csv'
        history = [object()]

    monkeypatch.setattr(requests, 'get', lambda url, timeout: Moved())

    def product(now, pos, net, **k):
        net.get('https://old.example/erddap/a.csv')
        net.get('https://old.example/erddap/b.csv')
        return [('waves', ['run_time_utc', 'v'], {'run_time_utc': 'r', 'v': '1'})]

    monkeypatch.setattr(registry, 'PRODUCTS', {'waves': product})
    cfg = write_config(tmp_path, position=LEGACY_CSV, products={'waves': {}})
    assert cli.main(['run', '--config', cfg, '--voyage', 'VOYAGE01', '--now', '2026-11-27T19:45:00Z']) == 0
    out = capsys.readouterr().out
    assert out.count('warning: old.example redirected to new.example; the data source may have moved') == 1
    assert 'downloaded' in out


def test_check_says_when_sea_ice_uses_the_default_hemisphere(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "probe_sources", lambda names: {n: "ok" for n in names})
    assert cli.main(["check", "--config", write_config(tmp_path, products={"sea_ice": {}})]) == 0
    out = capsys.readouterr().out
    assert out.count("  sea_ice: hemisphere not set, using antarctic") == 1
    assert cli.main(["check", "--config", write_config(tmp_path, products={"sea_ice": {"hemisphere": "both"}})]) == 0
    assert "hemisphere not set" not in capsys.readouterr().out
