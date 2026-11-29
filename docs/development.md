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
the `trajectory` and product time variables as "used in a non-standard way"). The checker prints a lot of
SyntaxWarning noise from its own code on newer Python versions; ignore it.

The tests in `tests/test_netcdf_cf.py` run this command on every NetCDF product file (the position-sampled products,
Argo core and biogeochemical, and drifters) and fail on any error or warning. They skip if the checker is not installed.

`netcdf.warn_out_of_range(path)` lists the variables with values outside their `valid_min`/`valid_max` (the `netcdf`
command prints them as `warning:` lines and the after-run build adds a count to its result). It reads the raw values with
auto-masking off, because the NetCDF libraries otherwise hide exactly the values it looks for; it skips NaN and fill, skips a
value whose quality flag is 3 or 4 (Argo's own "probably bad" and "bad"), and never changes a file.
`tests/test_netcdf_real_data.py` builds the files from the recorded real answers and compares every number with its CSV.
