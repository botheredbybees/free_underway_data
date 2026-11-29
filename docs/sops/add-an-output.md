# SOP: Add an output (a new kind of file or service the rows go to)

Who: Maintainer (a programmer who can read Python; no knowledge of this tool is assumed)
Time: 2 to 3 hours for an output that reads the CSV files and writes files; a day for one that talks to a server

## Purpose

Add a new output next to the three that exist (the CSV files, the NetCDF files and InfluxDB), switched on by a setting in the
configuration file, tested, documented, and unable to break a run. The worked example adds `jsonl`: after each run it writes
one JSON object per CSV row. The code is kept in `examples/add_an_output/`, so what this page shows is what the tests ran.

## When to use it

- You want the rows (or the CSV files) delivered somewhere new: another file format, a database, a message queue, a web service.

Not for a new data source: that is [Add a source](add-a-source.md). Not for a new way of finding the voyage or the ship's position
(an adapter): those are in `src/free_underway_data/voyage.py` and `position.py`, and the settings they take are listed in
`docs/adapters.md`. Not for changing what the existing outputs write: that changes files other people read, so read the rules in
`CONTRIBUTING.md` first.

## Before you start

You need a copy of the repository with the development environment ([docs/development.md](../development.md)), and the
suite must pass before you change anything. You need to understand the contract below. Read it first; every rule in it
exists because an existing output behaves that way.

**The contract of an output.** The runner and the command (`src/free_underway_data/runner.py` and `cli.py`) treat the three existing
outputs the same way. A new one must too:

| Rule | How the existing outputs do it | Where to see it |
|---|---|---|
| The CSV files are the record. An output reads them (or the rows that were just written) and **never changes** them or the state file. | NetCDF reads the CSV files. InfluxDB turns each row into a point and can turn any CSV file back into points (`backfill`). | `sinks/netcdf.py` `read_family`, `sinks/influx.py` `backfill_lines` |
| Everything an output writes can be **rebuilt** from the CSV files, so a lost or broken output is not a lost record. | The `netcdf` command rebuilds the files; `backfill` refills a bucket. | `docs/sops/recover-and-rebuild.md` |
| A **failure is reported and never fails the run**. The output returns text that starts with `ok` or `error`; it does not raise into the run. | NetCDF: `netcdf.build_after_run` catches everything and returns `error: <why>`. InfluxDB: the runner catches `InfluxError` and records `error: <why>`. | `sinks/netcdf.py` last function; `runner.py` end of `run` |
| The exit code of `run` does not depend on an output: only the products count (and a state file that could not be saved). | `cli.main` leaves the keys `influx` and `netcdf` out of the exit-code test. A new output's key must be added to that list. | `cli.py`, the last line of `main` |
| The result is **one short piece of text in the summary line**, under the output's name. | `netcdf ok: 4 file(s)`, `influx ok: 12 point(s)`, `influx skipped: the token variable INFLUX_TOKEN is not set` | `cli.py` |
| An output is **off unless the configuration turns it on**, and a `--dry-run` writes nothing and sends nothing. | `output.netcdf` defaults to `false`; `cli.main` only builds the NetCDF files `if not a.dry_run`. The runner says `N point(s) would be written` on a dry run. | `config.py` `DEFAULTS`; `cli.py` |
| A file is written under a **temporary name and then renamed**, so a reader never sees half a file. | NetCDF: `os.replace(tmp, path)`. | `sinks/netcdf.py` |
| A row that was cut off (a half-written last line) is **left out and counted**, never passed on. | `util.read_csv_rows` skips a row whose cell count differs from the header's and counts it in `.malformed`. | `util.py` |
| **Credentials never go in the configuration file.** The file names an environment variable (`token_env`); the value comes from the account file. | `output.influx.token_env`, `accounts.env_file`. A password written under `accounts` is refused. | `config.py`, `docs/sops/credentials.md` |
| An unknown setting is an **error** that names it, so the new setting must be added to the list of known ones. | `OUTPUT_KEYS`, `INFLUX_KEYS` in `config.py`. | `config.py` |

Choose how your output gets its data:

| Your output | Take the data from | Follow the pattern of |
|---|---|---|
| A file or a set of files, rebuilt each time | The **CSV files** after the run (the NetCDF way). Simplest, can be rebuilt by hand, and it keeps the cut-off-row rule for free. | `jsonl` in this SOP, `sinks/netcdf.py` |
| A server that takes one message per row or per batch | The **rows** the runner has just written (the InfluxDB way), plus a command that re-reads the CSV files to refill it. | `sinks/influx.py`, `runner.py` |

The worked example takes the first way. For the second, the same configuration, exit-code and test steps apply; the difference is
that the runner builds the messages while it runs (see how `runner.run` collects `influx_lines`), the output is sent once at the end
of the run, and a failure is stored in the state file's `status` block as well.

## Steps

1. Start from a clean copy, on a new branch, and run the whole suite. Note the numbers; they grow as tests are added.

   ```bash
   git switch -c add-jsonl-output
   .venv/bin/pytest -q
   ```

   ```
   ........................................................................ [ 78%]
   ...
   358 passed, 11 skipped, 14 deselected in 64.00s (0:01:04)
   ```

   If it does not pass now, stop: fix that first, so that every failure you see later is yours.

2. Copy the example output and its test into the package and the tests. The output goes in `src/free_underway_data/sinks/` under
   the name you want users to see (`jsonl`), and the test's import line is changed to point at it.

   ```bash
   cp examples/add_an_output/jsonl_output.py src/free_underway_data/sinks/jsonl.py
   cp examples/add_an_output/test_example_jsonl_output.py tests/test_jsonl_output.py
   sed -i 's/^from jsonl_output import/from free_underway_data.sinks.jsonl import/' tests/test_jsonl_output.py
   .venv/bin/pytest tests/test_jsonl_output.py -q
   ```

   ```
   ......                                                                   [100%]
   6 passed in 0.12s
   ```

   This is the whole output. It has one job: turn each day's CSV file into a `.jsonl` file.

   ```python
   """A minimal output, `jsonl`, used to teach docs/sops/add-an-output.md.

   After each run it writes one file per product for the UTC day of the run, `jsonl/<name>_<date>.jsonl`, with one JSON object per
   CSV row. It reads the CSV files and never changes them; the files can be rebuilt from the CSV files at any time.
   """
   import json
   import os

   from free_underway_data.registry import FILES
   from free_underway_data.util import read_csv_rows
   from free_underway_data.writer import day_file


   def json_line(row):
       """One CSV row as one JSON object. Values stay the text the CSV holds; an empty field (no value) is null."""
       return json.dumps({column: (value if value != '' else None) for column, value in row.items()})


   def write_day(folder, subproduct, now):
       """Rebuild the jsonl file of one product for the UTC day of `now` from its CSV file. The path written, or None when there is no CSV yet."""
       source = day_file(folder, subproduct, now)
       if not os.path.exists(source):
           return None
       with open(source, newline='') as f:
           rows = read_csv_rows(f)                       # a half-written line is left out, as in the other outputs
       path = os.path.join(folder, 'jsonl', os.path.basename(source)[:-len('.csv')] + '.jsonl')
       os.makedirs(os.path.dirname(path), exist_ok=True)
       tmp = path + '.tmp'
       with open(tmp, 'w') as f:
           f.write(''.join(json_line(row) + '\n' for row in rows))
       os.replace(tmp, path)                             # never a half-written jsonl file
       return path


   def build_after_run(cfg, voyage, names, now):
       """Called by the command after a run. Never raises: 'ok: N file(s)' or 'error: why'."""
       try:
           folder = os.path.join(cfg.output['root'], voyage, cfg.output['folder'])
           wanted = [sub for sub in FILES if sub in names or sub.removesuffix('_levels') in names]
           paths = [path for sub in wanted if (path := write_day(folder, sub, now))]
           return f'ok: {len(paths)} file(s)'
       except Exception as e:
           return f'error: {type(e).__name__}: {e}'
   ```

   The first test file checks the contract on a few CSV rows in a temporary folder (no internet, no ship). These are the first two
   of its six tests; the others check that running twice gives the same file, that a half-written CSV line is left out, that only
   the named products are written, and that a failure comes back as text and is never raised.

   ```python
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
   ```

3. Write the wiring tests before you wire anything. They check the configuration setting, the command, the dry run, a failure of
   the output and the exit code. They are in a file whose name does not start with `test_`, so that `pytest` does not collect it
   from `examples/` (they cannot pass until the wiring exists).

   ```bash
   cp examples/add_an_output/wiring_check_to_copy.py tests/test_jsonl_wiring.py
   .venv/bin/pytest tests/test_jsonl_wiring.py -q
   ```

   ```
   FAILED tests/test_jsonl_wiring.py::test_the_setting_is_accepted_defaults_to_off_and_is_checked
   FAILED tests/test_jsonl_wiring.py::test_a_run_writes_the_file_and_says_so
   FAILED tests/test_jsonl_wiring.py::test_the_output_is_off_by_default_and_a_dry_run_writes_nothing
   FAILED tests/test_jsonl_wiring.py::test_a_failure_of_the_output_is_reported_and_does_not_fail_the_run
   FAILED tests/test_jsonl_wiring.py::test_a_good_output_does_not_hide_that_every_product_failed
   5 failed in 0.40s
   ```

   Two of them, as written in the file:

   ```python
   def test_the_setting_is_accepted_defaults_to_off_and_is_checked(tmp_path):
       assert load_config(config(tmp_path, jsonl=True)).output["jsonl"] is True
       assert load_config(config(tmp_path)).output["jsonl"] is False
       with pytest.raises(ConfigError, match=r"output\.jsonl must be true or false"):
           load_config(config(tmp_path, jsonl="yes please"))
       with pytest.raises(ConfigError, match=r"output\.jsonll is not a known setting"):
           load_config(config(tmp_path, jsonll=True))


   def test_a_run_writes_the_file_and_says_so(tmp_path, monkeypatch, capsys):
       good_product(monkeypatch)
       assert run(write_config(tmp_path, jsonl=True)) == 0
       assert "sst_mur ok: 1 row(s); jsonl ok: 1 file(s)" in capsys.readouterr().out
       lines = (tmp_path / "V1" / "satellite_and_argo_data" / "jsonl" / "sst_mur_2026-11-27.jsonl").read_text().splitlines()
       assert json.loads(lines[0])["sst_degC"] == "1.5"
   ```

4. Add the setting to the configuration (`src/free_underway_data/config.py`). Three places: the list of known settings (without it,
   `output: {jsonl: true}` is refused as an unknown setting), the default (off), and the check that the value is `true` or `false`.

   ```diff
   --- a/src/free_underway_data/config.py
   +++ b/src/free_underway_data/config.py
   @@ -19,3 +19,3 @@ POSITION_KEYS = {"csv": ("path", "columns", "time_format"), "fixed": ("latitude"
    POSITION_COLUMN_KEYS = ("time", "latitude", "longitude")
   -OUTPUT_KEYS = ("folder", "netcdf", "influx", "root")
   +OUTPUT_KEYS = ("folder", "netcdf", "jsonl", "influx", "root")
    INFLUX_KEYS = ("enabled", "url", "org", "bucket", "token_env")
   @@ -27,3 +27,3 @@ DEFAULTS = {
        "position": {"max_age_hours": 3.0, "time_format": "%Y-%m-%d %H:%M"},
   -    "output": {"folder": "satellite_and_argo_data", "netcdf": False,
   +    "output": {"folder": "satellite_and_argo_data", "netcdf": False, "jsonl": False,
                   "influx": {"enabled": False, "token_env": "INFLUX_TOKEN", "bucket": "satellite_context"}},
   @@ -171,3 +171,3 @@ def load_config(source):
            errors.append("skip_voyages must be a list of voyage IDs")
   -    for label, flag in (("output.netcdf", output["netcdf"]),
   +    for label, flag in (("output.netcdf", output["netcdf"]), ("output.jsonl", output["jsonl"]),
                            ("output.influx.enabled", output["influx"].get("enabled") if isinstance(output["influx"], dict) else None)):
   ```

   A setting that holds a secret or a server address would also need its own block and its own list of known keys, as `INFLUX_KEYS`
   does, and its value must never be a password (name an environment variable instead).

   ```bash
   .venv/bin/pytest tests/test_jsonl_wiring.py -q
   ```

   ```
   FAILED tests/test_jsonl_wiring.py::test_a_run_writes_the_file_and_says_so
   FAILED tests/test_jsonl_wiring.py::test_a_failure_of_the_output_is_reported_and_does_not_fail_the_run
   2 failed, 3 passed in 0.17s
   ```

5. Call the output from the command (`src/free_underway_data/cli.py`), after the NetCDF build and inside the same
   `if not a.dry_run:` block (so a dry run writes nothing), and add its name to the list of keys that do not count towards the
   exit code.

   ```diff
   --- a/src/free_underway_data/cli.py
   +++ b/src/free_underway_data/cli.py
   @@ -141,5 +141,8 @@ def main(argv=None):
                results["netcdf"] = netcdf.build_after_run(cfg, voyage, names, now)
   +        if cfg.output["jsonl"]:
   +            from .sinks import jsonl
   +            results["jsonl"] = jsonl.build_after_run(cfg, voyage, names, now)
        print(f"free-underway-data {voyage}: " + "; ".join(f"{k} {v}" for k, v in results.items())
              + f"; downloaded {net.bytes / 1024:.0f} KB (not counting the Copernicus tool)")
   -    return 0 if any(v.startswith("ok") for k, v in results.items() if k not in ("influx", "netcdf")) else 1
   +    return 0 if any(v.startswith("ok") for k, v in results.items() if k not in ("influx", "netcdf", "jsonl")) else 1
    
   ```

   The second edit is easy to forget and it matters: an output's result starts with `ok` (`ok: 0 file(s)`), so without it a run in
   which every product failed would exit 0. Try it: take `"jsonl"` out of that list and run the wiring tests. Expected, and put back:

   ```
   FAILED tests/test_jsonl_wiring.py::test_a_good_output_does_not_hide_that_every_product_failed
   E   AssertionError: assert 0 == 1
   ```

   ```bash
   .venv/bin/pytest tests/test_jsonl_wiring.py -q
   ```

   ```
   .....                                                                    [100%]
   5 passed in 0.14s
   ```

6. Run the whole suite. **One existing test fails**, because the message for a misspelled output setting lists the known
   settings, and you have added one:

   ```bash
   .venv/bin/pytest -q
   ```

   ```
   FAILED tests/test_config.py::test_a_misspelled_output_setting_is_named_with_its_full_name_and_the_known_ones
   1 failed, 368 passed, 11 skipped, 14 deselected in 57.77s
   ```

   Change the expected text in that test, and in the three documents that quote the same message. Find them all with:

   ```bash
   grep -rn "known: folder, netcdf, influx, root" tests docs README.md --exclude=add-an-output.md
   ```

   ```
   tests/test_config.py:163:    assert "- output.netcdff is not a known setting (known: folder, netcdf, influx, root)" in _problems(
   docs/sops/troubleshoot.md:132:| `- output.netcdff is not a known setting (known: folder, netcdf, influx, root)` or ...
   docs/sops/update.md:94:   `- output.netcdff is not a known setting (known: folder, netcdf, influx, root)` and ...
   docs/quickstart.md:334:- A misspelled or unknown setting anywhere in the configuration file is an error, ...
   ```

   ```bash
   sed -i 's/known: folder, netcdf, influx, root/known: folder, netcdf, jsonl, influx, root/' tests/test_config.py docs/quickstart.md docs/sops/troubleshoot.md docs/sops/update.md
   .venv/bin/pytest -q
   ```

   ```
   ........................................................................ [ 20%]
   ...
   369 passed, 11 skipped, 14 deselected in 50.85s
   ```

   If your output reads data the golden tests compare (CSV files), also run them. An output that only reads the CSV files cannot
   change them, so for `jsonl` this is a check, not a need:

   ```bash
   LEGACY_SIDECAR_DIR=<folder holding satellite_and_argo_sidecars.py> .venv/bin/pytest tests/golden -q
   ```

   ```
   ...........                                                              [100%]
   11 passed in 1.44s
   ```

7. Document it. A user must be able to find the setting. At least:

   | Where | What to add |
   |---|---|
   | `docs/adapters.md`, the table of settings | one row: the setting, its default and what it does |
   | `docs/sops/operate-and-monitor.md`, the table of log-line words | what `jsonl ok: N file(s)` and `jsonl error: ...` mean and what to do |
   | `docs/quickstart.md` | one line where the NetCDF output is introduced, if users are expected to turn it on |
   | `CHANGELOG.md` | a line under "Added" (a new setting that is off by default is not a breaking change) |

   For the example, the row in `docs/adapters.md` is:

   ```diff
   --- a/docs/adapters.md
   +++ b/docs/adapters.md
   @@ -240,2 +240,3 @@ cache_dir: ./cache
    | `output.netcdf` | `false` | build the NetCDF files from the CSV files after each run |
   +| `output.jsonl` | `false` | write one JSON line per CSV row into `jsonl/` after each run (an example output) |
    | `output.influx` | off | write the same values into InfluxDB 2 (`enabled`, `url`, `org`, `bucket` (default `satellite_context`), `token_env`) |
   ```

8. Try it for real, with the fake ship from `examples/fake_ship` (it needs the internet and no account). Copy it somewhere outside the
   repository, add `jsonl: true` under `output:`, and run it with the command from your environment:

   ```bash
   cp -r examples/fake_ship ~/fake_ship_jsonl
   cd ~/fake_ship_jsonl
   sed -i 's/^  netcdf: true .*/&\n  jsonl: true/' config.yaml
   mkdir -p out/FAKE01
   ~/free_underway_data/.venv/bin/free-underway-data run --config config.yaml --dry-run | tail -n 1
   ls out/FAKE01
   ```

   ```
   free-underway-data FAKE01: sea_ice ok: 1 row(s); sst_mur ok: 1 row(s); chlorophyll_noaa20 ok: 1 row(s); argo ok: 2010 row(s); argo_bgc ok: 0 row(s); drifters ok: 0 row(s); downloaded 1070 KB (not counting the Copernicus tool)
   ```

   The `ls` prints nothing: the dry run wrote nothing. Now the real run:

   ```bash
   ~/free_underway_data/.venv/bin/free-underway-data run --config config.yaml
   ls out/FAKE01/satellite_and_argo_data/jsonl
   head -n 1 out/FAKE01/satellite_and_argo_data/jsonl/sst_mur_*.jsonl
   wc -l out/FAKE01/satellite_and_argo_data/jsonl/sst_mur_*.jsonl out/FAKE01/satellite_and_argo_data/noaa_coastwatch/sst_mur/*.csv
   ```

   ```
   free-underway-data FAKE01: sea_ice ok: 1 row(s); sst_mur ok: 1 row(s); chlorophyll_noaa20 ok: 1 row(s); argo ok: 2010 row(s); argo_bgc ok: 0 row(s); drifters ok: 0 row(s); netcdf ok: 4 file(s); jsonl ok: 5 file(s); downloaded 121 KB (not counting the Copernicus tool)
   argo_profile_levels_nearby_2026-11-29.jsonl
   argo_profiles_nearby_2026-11-29.jsonl
   chlorophyll_noaa20_2026-11-29.jsonl
   sea_ice_2026-11-29.jsonl
   sst_mur_2026-11-29.jsonl
   {"run_time_utc": "2026-11-29T07:42:44Z", "ship_time_utc": "2026-11-29T07:42:44Z", "ship_latitude": "-60", "ship_longitude": "140", "product_valid_time_utc": "2026-11-27T09:00:00Z", "product_age_days": "1.95", "sst_degC": "0.281", "sst_box_mean_degC": "0.281", "sea_ice_fraction": null, "box_cells": "121", "source": "NOAA CoastWatch ERDDAP jplMURSST41 (MUR v4.1)"}
   ```

   (The `wc` lines, after the sample row:)

   ```
     1 out/FAKE01/satellite_and_argo_data/jsonl/sst_mur_2026-11-29.jsonl
     2 out/FAKE01/satellite_and_argo_data/noaa_coastwatch/sst_mur/sst_mur_2026-11-29.csv
     3 total
   ```

   Your numbers and times will differ. The `.jsonl` file must have one line fewer than its CSV file (the CSV has the header).

9. Add the line for your change to `CHANGELOG.md`, tick the pull request checklist in `CONTRIBUTING.md`, and open the pull request.
   The example `jsonl` output is a teaching aid: **do not merge it into the real tool** unless you also want it as a feature. To
   keep the example clean for the next reader, leave `examples/add_an_output/` as it is.

## How to check it worked

- [ ] `.venv/bin/pytest -q` passes, with your two new test files (`tests/test_<name>_output.py`, `tests/test_<name>_wiring.py`).
- [ ] With the setting off (the default) nothing changes in a run's summary line or files.
- [ ] With the setting on, the summary line has `<name> ok: ...`, and the files are what you expect.
- [ ] With the output broken on purpose (a file where its folder should be), the summary line says `<name> error: ...` and the exit code is still 0.
- [ ] With every product failing and the output working, the exit code is 1 (the wiring test for it passes).
- [ ] `--dry-run` writes nothing.
- [ ] The CSV files are byte for byte what they were (the example's test compares them).
- [ ] The setting is in `docs/adapters.md` and the log-line word is in `docs/sops/operate-and-monitor.md`.

## If it goes wrong

| What you see | What to do | Where to look |
|---|---|---|
| `- output.<name> is not a known setting (known: ...)` in a real run, or `assert 2 == 0` in a wiring test | The setting is not in `OUTPUT_KEYS` (step 4). | `src/free_underway_data/config.py` |
| `KeyError: '<name>'` in many existing tests at once | The setting has no default in `DEFAULTS` (step 4); the command reads `cfg.output["<name>"]`. | `config.py`, `DEFAULTS` |
| `output.<name> must be true or false` is not raised for `"yes please"` | The check in `load_config` is missing the new setting (step 4). | `config.py`, the `for label, flag in (...)` line |
| A run exits 0 although every product failed | The output's key is not in the list of keys left out of the exit code (step 5). | `cli.py`, last line of `main` |
| The output's line is missing from the summary, though the setting is on | The call is missing, or is outside the `if not a.dry_run:` block (step 5). | `cli.py` |
| A test for an existing document fails after you add the setting | A document quotes the list of known settings (step 6). | `grep -rn "known: folder" tests docs` |
| The output breaks the run with a traceback | It raised an error into the run. Wrap the body so that it returns `error: <why>`, as `build_after_run` does (the failure test in step 2 covers this). | the output's `build_after_run` |
| Your output sends data to a server and the test needs the server | Do not test against a real server. Give the output the function that sends (`post=`), and pass a fake in the test, as `Influx(post=...)` does in `tests/test_influx.py`. | `sinks/influx.py`, `tests/test_influx.py` |
| Two runs give different files from the same CSV files | The output is not rebuilt from the CSV files each time (it appends). Rebuild the whole day's file, as the example does, or make appending safe against a repeat. | the output |
