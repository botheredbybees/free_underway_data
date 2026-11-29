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

Tests that need the internet are skipped by default (`-m network` runs them). The golden tests skip unless their
environment variable is set. The CF tests build tiny files in a temporary folder and need no network.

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
`.github/workflows/smoke.yml` runs the same command every Monday at 06:00 UTC and opens an issue when it fails; give it the
two Copernicus values as repository secrets to cover those four tests as well.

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
