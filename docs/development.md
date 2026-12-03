# Development

## Set up

```
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -e '.[dev,cf]'
```

`dev` brings pytest, xarray and netCDF4; `cf` brings the CF checker (`cfchecker`).

## Run the tests

```
.venv/bin/pytest -q
```

A normal run ends with a line like `618 passed, 12 skipped, 14 deselected`. That is a clean result:

- **14 deselected** are the live tests, which call the real servers and are left out unless you ask (`-m network`, below).
- **12 skipped** are the golden tests. They compare this tool's CSV files byte for byte with the older single-file script it grew
  out of, so they need a copy of that script (`LEGACY_SIDECAR_DIR=<folder> .venv/bin/pytest tests/golden`). Only the maintainers
  have it. The recorded server answers they use are in `tests/golden/responses/`, and the other tests use them too, so you lose no
  coverage of your own change by leaving the golden tests skipped.

The CF tests build tiny files in a temporary folder and need no network.

## Add a test

Put a test for a new source in `tests/test_<source>.py`, next to the existing ones, and a test for any behaviour you change in
the test file of the module you changed. The pattern for a source is the one in `tests/test_coastwatch.py`:

1. Make a fake network object whose `get(url)` returns recorded text for the first URL fragment that matches (the `FakeNet`
   class at the top of that file; copy it).
2. Call the fetch function with a fixed `now` and a fixed position, so the answer never depends on the clock.
3. Assert on the row it returns, and also on the URL it asked for: a wrong box or dataset name returns a believable row from the
   wrong place, and only the URL check catches it.
4. Add a case for each way the source can go wrong (wrong unit, no cells, an error answer). A source problem must raise
   `ProductError` with a plain message.

Then run `.venv/bin/pytest -q`. `tests/test_registration.py` fails if a new product is missing from the InfluxDB file list, the NetCDF
descriptions or the server-address list that `check` probes (products that need an account are exempt from the last), so a
forgotten registration shows up there. [Add a source](sops/add-a-source.md) walks through the whole
change, including where each registration goes. A test you write should fail when the code it covers is broken: break the code on
purpose once, see the test fail, then restore it.

## Python and dependency versions

Which versions have been tried (as of 2026-11-29):

| What | Result |
|---|---|
| Python 3.10, 3.11, 3.12 and 3.13 on Linux, newest dependencies | The whole test suite passes on each. GitHub runs it on every change (`.github/workflows/tests.yml`). |
| Python 3.10 with every dependency at the lowest version `pyproject.toml` allows (numpy 1.24.0, netCDF4 1.6.0, requests 2.28.0, pyproj 3.4.0, Pillow 10.0.0, PyYAML 6) | The whole test suite passes. The Copernicus Marine package was not part of this run. |
| Python 3.12 on a ship's Linux computer (Rocky Linux), all ten products, with the Copernicus account | Works (a trial run beside another job, from 2026-11-29). |
| Python 3.14 or newer, Python 3.9 or older (the installer refuses it), macOS, Windows | **Not tried.** |
| A version in between the lowest and the newest of a dependency | Not tried one by one. If a new combination breaks, the tests show it: please open an issue with the output of `pip freeze`. |

Until 0.1.1 the tests had only been run on Python 3.12. On 3.10 the NetCDF files could not be written (see `CHANGELOG.md`).

To repeat the lowest-version run on your own computer:

```
uv venv --python 3.10 /tmp/fud-low
uv pip install --python /tmp/fud-low/bin/python --resolution lowest-direct -e '.[dev]'
/tmp/fud-low/bin/pytest -q
```

Before a release, look at the four results of the "tests" workflow on GitHub (one for each Python version) as well as your own run.

## Check a NetCDF file against the CF conventions

```
.venv/bin/cfchecks -v 1.8 path/to/file.nc
```

Read the three summary lines at the end:

```
ERRORS detected: 0
WARNINGS given: 0
INFORMATION messages: 2
```

Errors and warnings must both be 0. Information messages are fine (the checker notes `cf_role` and `calendar` on
the `trajectory` and product time variables as "used in a non-standard way"; the Argo file has more of them, about a dozen,
for the same reason on its profile variables). The checker prints a lot of
SyntaxWarning noise from its own code on newer Python versions; ignore it.

The tests in `tests/test_netcdf_cf.py` run this command on every NetCDF product file (the position-sampled products,
Argo core and biogeochemical, and drifters) and fail on any error or warning. They skip if the checker is not installed.

`netcdf.warn_out_of_range(path)` lists the variables with values outside their `valid_min`/`valid_max` (the `netcdf`
command prints them as `warning:` lines and the after-run build adds a count to its result). It reads the raw values with
auto-masking off, because the NetCDF libraries otherwise hide exactly the values it looks for; it skips NaN and fill, skips a
value whose quality flag is 3 or 4 (Argo's own "probably bad" and "bad"), and never changes a file.
`tests/test_netcdf_real_data.py` builds the files from the recorded real answers and compares every number with its CSV.

## Live smoke tests

`tests/smoke/test_live_sources.py` calls every source once, for real, at (60 S, 140 E) and, for sea ice, Argo and
drifters, also at (80 N, 0 E) to cover the Arctic. It is not part of the ordinary run. Run it with:

```
.venv/bin/pytest -m network tests/smoke -q
```

A test passes when the call returns without an error and its rows carry the expected columns. An empty Argo or drifter
list and an empty chlorophyll value (cloud) are passes. The four Copernicus Marine tests are skipped unless
`COPERNICUSMARINE_SERVICE_USERNAME` and `COPERNICUSMARINE_SERVICE_PASSWORD` are set. The workflow
`.github/workflows/smoke.yml` runs the same command every Monday at 06:00 UTC and opens an issue when it fails, listing the tests that failed. A later failed run adds a comment to the open
issue instead of opening another, and the first run that passes closes it. Give it the two Copernicus values as repository secrets to cover
those four tests as well.

## Clean-machine check

On 2026-11-29 the install and the fake-ship walk-through were followed literally on a computer state with no access to the
development environment: a new empty folder as the home folder, a new environment made with `uv venv --python 3.12`
(also tried: `python3 -m venv` and `pip install ".[all]"`, as the main README says), the repository copied in without its
`.venv`, the environment switched on only where the document says so, and the real internet. Every command in `README.md`
("Try it in five minutes") and `examples/fake_ship/README.md` ran and gave the output the document shows, apart from the
corrections made that day: the command was not found until the environment was switched on (the documents now say so), the
first-run download is about 1 MB rather than "a few hundred kilobytes", and the dry run prints rows and not one line per
product.

What came back at 60 S, 140 E for 2026-11-29 (06:30 UTC):

| Product | Result |
|---|---|
| `sea_ice` | a value: 0 % concentration, ice edge 433 km away, map of 2026-11-27 |
| `sst_mur` | a value: 0.28 degC, field of 2026-11-27 |
| `chlorophyll_noaa20` | no value at the point (cloud); the box held 42 cells, 10 % valid, mean 0.16 mg/m3; the latest field was 12 days old |
| `argo` | 2 profiles within 300 km (2008 levels written) |
| `argo_bgc` | none in range (normal) |
| `drifters` | none in range (normal) |
| Copernicus products | not run (no account); not part of the example |

A second run straight after added one row each for the three position-sampled products and none for Argo, as documented.
The four NetCDF files all passed `cfchecks -v 1.8` with 0 errors and 0 warnings (2 information messages each, 12 for Argo).
The live smoke test passed at the same time, including the Arctic point (80 N, 0 E), where 3 Argo profiles and 61 drifter
fixes were in range.
