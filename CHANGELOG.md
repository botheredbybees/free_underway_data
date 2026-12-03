# Changelog

All notable changes to this tool are listed here, newest first. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the version numbers follow [Semantic Versioning](https://semver.org/):
a change to a setting in the configuration file, or to the name or order of a CSV column, is a **breaking** change and is listed
under "Changed" with what to do about it. Data officers: read the entries between your version and the one you are moving to
before you update ([docs/sops/update.md](docs/sops/update.md)).

## Unreleased

### Added

- **The InfluxDB points of Argo (`argo_profiles`, `argo_bgc_profiles`) and drifters carry `lag_from_ship_hours`.** The hours from the
  observation to the ship's position fix (positive when the observation is older), so a dashboard can keep only the profiles and fixes that
  are close in time as well as in space (`distance_km` was already there). The CSV rows already had `distance_km` and an age counted to the
  run's time, and are unchanged: the new field is worked out from the `ship_time_utc` column and the observation time, so `backfill` gives
  it too. Older points do not have it until `backfill` is run again. See [Products](docs/products.md).

- **`history --valid-on-day` takes the field valid on the sample day.** Without it, `history` imitates the ship and uses a daily product
  once it is a day old (the Bremen sea ice map from yesterday back). For an analysis the field valid on the day itself is better. With the flag,
  `sea_ice`, `sst_mur`, `chlorophyll_noaa20`, `sst_ostia`, `chlorophyll_copernicus` and `currents_sea_level` take the field whose valid date is the
  sample's UTC day; a day with no field gives an empty row and the run says so, and no other day is used. Those rows end `[backfilled, valid-on-day]`
  in `source`. Waves, Argo and drifters are as at the sample time. A folder made with the flag cannot be mixed with one made without it (use a new
  `--out-root`). Live runs and `history` without the flag write the same files as 0.3.2. A setting needs no change. See
  [History](docs/sops/history-past-voyages.md).

## 0.3.2 - 2026-11-30

### Added

- **`history --influx` sends the samples to InfluxDB.** The adjusted Argo BGC values (and the adjusted temperature and salinity of the
  Argo summary points) are in no CSV, so `backfill` could not give them to the past voyages, and `history` did not write to InfluxDB. With
  `--influx`, `history` builds the InfluxDB writer from `output.influx` (as `run` does) and sends each sample's points as it goes; the last line
  says how many. It is off unless the option is given, so a `history` run still never touches InfluxDB by accident. The configuration must have
  `output.influx.enabled: true` and the token set (otherwise exit 2); a failed InfluxDB write stops the run and leaves the sample unfinished, as a full
  disk does. Use a new `--out-root`: finished samples are not repeated. See [History](docs/sops/history-past-voyages.md). A setting needs no change.

## 0.3.1 - 2026-11-30

### Added

- **`check` tries the Copernicus Marine account.** When a product that needs the account is enabled, `check` now ends with
  `copernicus: account accepted`, or `copernicus: the account was REFUSED ...` when the username or password is wrong, or
  `copernicus: could not check the account ...` when the server did not answer (the exit code is not changed by any of the three).
  Before, `check` printed nothing for the four Copernicus products unless the account variables were missing. It uses the toolbox's own
  credential check and stores no login file. A setting needs no change.

## 0.3.0 - 2026-11-30

### Added

- **The `argo_profiles` points in InfluxDB carry the adjusted temperature and salinity.** New fields `temp_adjusted_degC`,
  `psal_adjusted_psu` (numbers) and `temp_adjusted_qc`, `psal_adjusted_qc` (text), taken from the same level as the raw `temp_degC` and
  `psal_psu` (the shallowest level with a temperature, within 15 dbar), so a dashboard can prefer the adjusted value and fall back to the
  raw one. A float in real-time mode has no adjusted values: the fields are left out of its point. Nothing else changes: the CSV columns
  of the profile file, the levels file and the NetCDF files are as they were (the values are already in the levels file), and a setting
  needs no change. `backfill` builds the same fields from the levels file, so to give points written earlier the new fields run
  `free-underway-data backfill` once for the voyage (it is safe to repeat; see [Recover and rebuild](docs/sops/recover-and-rebuild.md)).
- **The `argo_bgc_profiles` points in InfluxDB carry each sensor's adjusted value and flag.** New fields: `doxy_adjusted_umol_kg`,
  `nitrate_adjusted_umol_kg`, `ph_adjusted_total`, `chla_adjusted_mg_m3`, `bbp700_adjusted_per_m`,
  `downwelling_par_adjusted_umol_quanta_m2_s` (numbers) and `doxy_adjusted_qc`, `nitrate_adjusted_qc`, `ph_adjusted_qc`,
  `chla_adjusted_qc`, `bbp700_adjusted_qc`, `par_adjusted_qc` (text), taken from the same level as that sensor's raw value, and
  `temp_adjusted_degC`, `psal_adjusted_psu`, `temp_adjusted_qc`, `psal_adjusted_qc` from the level of the temperature. A sensor with
  no adjusted value (real-time mode, or no adjustment) has the fields left out of its point, never 0 or empty text. The run now also
  asks ERDDAP for the `_adjusted` and `_adjusted_qc` variables of the biogeochemical dataset (all exist in it). **Live only:** the two
  BGC CSV files and the NetCDF files are exactly as they were (a column added part way through a day would put longer rows under the
  old header), so these values are in no file, `backfill` cannot rebuild them (it sends the raw fields only and does not remove adjusted
  fields a live run wrote), and profiles written before this change cannot get them. No setting changes.

### Checks made for this release

- The weekly-style smoke test was run against the real servers without the two Copernicus account variables, so the four Copernicus
  products (`currents_sea_level`, `waves`, `chlorophyll_copernicus`, `sst_ostia`) were **not** checked live for this release; they are
  covered by the unit and golden tests, and run on a ship that has the accounts.

## 0.2.0 - 2026-11-30

### Added

- **`free-underway-data history`: make the files for a voyage that is already over.** From a track file (a CSV of `time_utc,latitude,longitude`,
  one line for each hour) it takes the ship's position at each sample time, asks each product for the data as it was at that time, and
  writes the same CSV and NetCDF files as the live job, into a folder of its own (`--out-root`, which must be given). One sample a
  day at 12:00 UTC by default (`--every`, `--at-hour`, `--from`, `--to`). Rows end their `source` text with `[backfilled]`, and
  `BACKFILLED.txt` is written in the data folder. Samples that finished are remembered, so running the same command again repeats
  only the failed ones; a day file that was not written by `history` is never touched; the live state file is never used.
  Where a provider has no data for the days of a voyage (the four Copernicus products have short near-real-time archives) the product
  is skipped and the output says so (`--ignore-history-limits` tries anyway). See [History: files for past voyages](docs/sops/history-past-voyages.md).
  A sample never uses data from after its own time: daily products are used once they are a day old. A run that stops while writing
  is reported as unfinished at the next run instead of being skipped or repeated unseen. The track file's times must say they are UTC
  (`Z`). `--out-root` may not be the configuration's live `output.root`.
  Nothing changes for the live commands: their requests to the data servers are exactly what they were.

## 0.1.1 - 2026-11-29

Two fixes from the first runs on GitHub's test machines and on a ship computer. Nothing to change in your configuration.

### Fixed

- **NetCDF files could not be written on Python 3.10** with NetCDF4 1.7.4 and numpy 2.2: the text variables (the voyage name and
  the source of each row) failed with `AttributeError: 'numpy.bytes_' object has no attribute 'encode'`, so every run that built a
  NetCDF file reported an error. The text is now converted to characters without the helper that fails. The CSV files were never
  affected. Python 3.11 to 3.13 were not affected.
- **Two runs could overlap on a CIFS (Windows file share) mount.** On such a mount the second run is told "Permission denied",
  not "would block", when the first run holds the lock; the tool took that for a filesystem that cannot lock and went ahead. It now
  stops with `another run is already using <state file>; nothing done`, as it does on a local disk. Found by running on a real
  CIFS mount; the earlier test used a stand-in. Only matters if `state_file` is on a network share and two runs can start together.

### Documentation

- The pages that said the Copernicus products, the `openvdm` voyage adapter, the install from GitHub and the lock on a CIFS share were
  "not tested" now say what was tried on a real ship computer on 2026-11-29 and what has not been tried yet: Copernicus far south,
  near ice and in the Arctic, and a real InfluxDB. A new table in `docs/development.md` lists the Python and dependency versions tried.

## 0.1.0 - 2026-11-29

The first release.

### Added

- Ten products sampled at the ship's position, each written to a daily CSV file in the voyage folder: `sea_ice`, `sst_mur`,
  `chlorophyll_noaa20`, `argo`, `argo_bgc`, `drifters` (no account needed) and `currents_sea_level`, `waves`,
  `chlorophyll_copernicus`, `sst_ostia` (a free Copernicus Marine account). Every row carries the product's valid time, its age in
  days and its source. An empty field means no value; nothing is interpolated.
- A choice of hemisphere for sea ice (`products.sea_ice.hemisphere`: `antarctic`, `arctic`, `both` or `none`).
- Three outputs: the CSV files (the record), CF-1.8 NetCDF files built from them (`output.netcdf`, and the `netcdf` command), and
  InfluxDB 2 points (`output.influx`, and the `backfill` command).
- Four commands: `run` (with `--dry-run`), `check`, `netcdf` and `backfill`, with exit code 0 for fine or nothing to do yet,
  1 for a run that did not work and 2 for a wrong configuration.
- Adapters for the voyage (`openvdm`, `fixed`, `command`, `date`) and for the ship's position (`csv`, `erddap`, `influx`, `fixed`).
- Validation of the configuration: every problem is listed at once, an unknown setting is an error that names the setting and
  the known ones, and a password or token written in the file is refused.
- Standard operating procedures for a ship's data officer (`docs/sops/`: install, update, roll back, integrate, send ashore,
  operate, voyage start and end, troubleshoot, credentials, recover, publish) and for maintainers (add a source, add an output,
  release), with two tested worked examples in `examples/`.
- Registration tests (`tests/test_registration.py`): the suite fails, and names the missing place, when a product is not in the InfluxDB
  descriptions (`sinks/influx.py`), not in the NetCDF descriptions (`sinks/nc_specs.py`, except Argo, Argo BGC and drifters, which have
  their own builders) or, for a product that needs no account, not among the addresses `check` probes (`cli.py`).
- Tests: the unit suite, golden tests that compare the CSV output with the script this tool grew out of (they skip unless
  `LEGACY_SIDECAR_DIR` is set), a CF-checker test of every NetCDF product, and a weekly smoke test against the real servers
  (`pytest -m network tests/smoke`, run by `.github/workflows/smoke.yml`).

### Changed

- Nothing: this is the first release.

### Fixed (found by the final review)

- A position CSV whose last line was cut off in the middle of a number (for example `140.12` of `140.12345`) was accepted and the
  whole run sampled the wrong place. A line is now used only when the file ends with a newline after it and it has as many cells
  as the header.
- The `erddap`, `influx` and `fixed` position sources skipped the range check and the 0 to 360 wrap that the `csv` source had, and
  a NaN position crashed with a traceback. Every source now goes through one check (finite numbers, latitude -90 to 90, longitude
  -360 to 360 wrapped into -180 to 180, otherwise "no position"), and a `fixed` position outside those limits is a
  configuration error.
- A failure part-way through an Argo (core or BGC) or drifter run, for example an HTTP 503 on the third profile, left the profiles
  already handled marked as seen although their rows were never written, so they were never listed again. The state now changes
  only after every profile of the run was handled, so a failed run changes nothing and the next run lists them all.
- InfluxDB tagged every `sea_ice` point `dataset=asi-AMSR2-s3125-v5.4`, the Antarctic dataset, including Arctic rows. A row whose
  `source` ends `(Arctic grid)` is now tagged `asi-AMSR2-n3125-v5.4`.
- The sea ice cache cleaner deleted every file older than seven days in `cache_dir`, not only its own downloads. It now deletes only
  files named `asi-AMSR2-*.tif` and `asi-AMSR2-*.tif.part`, so `cache_dir` can be a folder that holds other files.
- A state file that could not be saved (a read-only home folder, a full disk) gave a traceback after the CSV rows were written, so
  every later run repeated the Argo profiles. The run now prints `warning: could not save the state file <path>: <reason>; ...`
  (and, after the second review, exits 1: see below). A real `run` also takes a lock on `<state_file>.lock`: a run that starts while another uses the same
  state file prints `another run is already using <path>; nothing done` and exits 0. `check` reports
  `state file <path>: its folder is writable` or `... is NOT writable` (exit 1).
- Argo and drifter searches at high latitude missed records inside the radius. Below 70 degrees of latitude the query is
  unchanged (longitude half-width `radius / (111.2 cos latitude)`). From 70 degrees the longitude half-width is the exact one for a
  circle on a sphere, `asin(sin(radius / R) / cos(latitude))` (the old formula was too narrow at 80 and 85 degrees: at 80 S a
  500 km drifter search missed about 6 % of the circle), and the box gets a 0.001 degree pad because the query writes three
  decimals. When the circle reaches 89.5 degrees of latitude the whole longitude range (-180 to 180) is asked for, because the
  cosine of the latitude explodes or is capped there, and the great-circle distance filter keeps what is inside the radius.
- Tests that need no private legacy script now pin three behaviours that only the legacy comparison guarded: the current direction
  (the direction the water flows toward: north 0, east 90, south 180, west 270), the exact CoastWatch search boxes (SST plus or
  minus 0.05 degrees, chlorophyll plus or minus 0.1), and the sea ice hemisphere at the equator (with `hemisphere: both`, exactly
  latitude 0 selects the Arctic grid; this is now documented).
- The VIIRS NOAA-20 chlorophyll dataset moved: `nesdisVHNnoaa20chlaDaily` on `coastwatch.pfeg.noaa.gov` answers 302 to
  `noaacwN20VIIRSchlaDaily` on `coastwatch.noaa.gov` (same variable `chlor_a`, same units). The package now asks the new address;
  the `source` text of `chlorophyll_noaa20` rows and the InfluxDB `dataset` tag name the new dataset (rows written earlier keep the old
  name, and a dashboard that filters on the old `dataset` tag needs the new value); `check` probes the new host; and a `chlor_a`
  unit other than `mg m^-3` is refused. MUR (`jplMURSST41`) is still served from `coastwatch.pfeg.noaa.gov` without a redirect.
  A redirect to another host is now followed as before but reported: the run's summary line ends `warning: <host> redirected to
  <host>; the data source may have moved`, once per pair.
- A `voyage.source: command` command that ran longer than 30 seconds ended the job with a traceback. It is now reported as
  `nothing written: voyage command timed out after 30 s` (exit 1).
- A value that comes from a remote server (an Argo platform number, a drifter code) was put into the next query as it was, so a
  value holding `&` could have added a constraint. These values are now percent-encoded; the queries for ordinary values are
  unchanged.
- A sea ice download that answered 200 with a web page (a ship proxy or login page) was cached under the map's name and reused for
  that day, so every run then failed in the TIFF reader. A download is now kept only if it starts with a TIFF signature; a web page
  is treated like a missing day (the run tries the day before) and is never written, and a page cached by an earlier version is
  fetched again.
- Dataset IDs, server addresses, the cache folder default and the voyage pattern were each written out in several places (the
  InfluxDB dataset tags, `check`'s server list, the configuration defaults), which is how the Arctic sea ice tag and the stale
  chlorophyll address went wrong. Each is now defined once, in the module that fetches the data, and the others import it; a test
  fails when a second copy of one of them appears in the package.
- `products.sea_ice` without a `hemisphere` silently used the Antarctic grid (a ship in the Arctic got an empty concentration).
  The default is unchanged, but `check` now prints `sea_ice: hemisphere not set, using antarctic`, and `docs/products.md` and the
  quickstart say so.
- The `README.txt` that a run writes in the voyage folder credited every provider whatever was switched on (it always said
  "Generated using E.U. Copernicus Marine Service Information" and had no line for the OSMC drifters). It now credits only the
  providers of the enabled products, each once, and says to check the terms of use. The file is still written once: delete it to get a
  new one after switching on another product.
- The documents said that the repository holds no data. `tests/golden/responses/` holds a few small recorded answers from public
  servers (NOAA CoastWatch, Ifremer Argo, NOAA OSMC), used only by the tests and not in the installed package; `README.md`,
  `docs/terms.md` and `tests/golden/README.txt` now say so with the sources, their terms and their acknowledgements, and a test fails
  if those files pass 300,000 bytes.
- The NetCDF documents said that no value is ever dropped, which is true of the file but not of every reader: see "Known
  limitations" for what `netCDF4`, `xarray`, pandas and `ncdump` do with a value outside `valid_min`/`valid_max`.

### Fixed (found by the second review)

- A filesystem that cannot lock files (a network mount without a lock daemon: `ENOLCK`, `EOPNOTSUPP`) made every run end with a
  traceback before anything was fetched. Only a busy lock now stops a run; any other lock error prints `warning: could not lock
  <path>.lock (<reason>); runs that overlap could repeat Argo rows` once and the run goes ahead without a lock.
- A state file that could not be saved printed a warning but the run still exited 0, so cron and the health check never saw it
  while every later run repeated the Argo profiles. The run now exits 1 (the warning says `the CSV files were written`);
  `--dry-run` never saves the state and is not affected.
- The position CSV rule "as many cells as the header" refused files that are well formed: a header with a trailing comma, and rows
  with a quoted comma in a field (`no valid position`). Header and rows are now read as CSV (a quoted comma is one cell), a header
  with trailing empty names accepts rows with or without them, a file that ends with a lone `\r` counts as terminated, and a UTF-8
  byte order mark no longer hides the first column name (`_time`).
- The Argo and drifter search box that asks for every longitude near a pole had no pad and a slightly short latitude half-width,
  so a record at the equatorward edge of the circle could be rounded out of the query (33 of 3600 points of a 500 km circle at
  88 S). It now has the same latitude half-width and pad as the exact box. Queries below 70 degrees are unchanged.
- A `fixed` position written as a quoted number (`latitude: "-60"`) was refused after the range check was added, though `float()`
  reads it. Any text that reads as a finite number is accepted again for `position.latitude` and `position.longitude`, still
  range-checked.
- The Bremen map check refused BigTIFF files (`II+\x00`, `MM\x00+`) as "not a TIFF map"; the classic and the BigTIFF signatures,
  in both byte orders, are now accepted (a web page still is not).
- The `chlor_a` unit check was an exact text match, so a respelling of the same unit stopped the product. The unit text is now
  compared in lower case without spaces, dots and stars, and `mg m^-3`, `mg m-3`, `mg/m3` and `mg/m^3` are accepted; a different
  unit (`ug/L`, `K`) is still refused, and so is a positive exponent (`mg m^3`, `mgm3`), which is a different unit.
- Smaller corrections: `docs/products.md` no longer says the
  old VIIRS dataset was served "until 29 November 2026" (that is the day the redirect was seen); the troubleshooting page lists a
  killed run as a cause of repeated Argo rows, and the unit refusals of `sst_mur` and `chlorophyll_noaa20`; the pasted `check`
  output in the SOPs shows the `state file` line. New tests: a leftover `.tmp` NetCDF file from a crashed write is overwritten by
  the next build, a crash while writing leaves the earlier file alone, and the scrub test's patterns match in any letter case.

### Known limitations

- The NetCDF files carry `valid_min` and `valid_max` on most variables. The values themselves are stored exactly as in the CSV files
  (nothing is clipped or dropped, and the `netcdf` command prints a `warning:` for each variable that holds one outside its range),
  but a reader that follows the NetCDF valid-range rule shows such a value as missing: `netCDF4.Dataset` does (call
  `set_auto_mask(False)` to read it as stored), `xarray.open_dataset`, pandas through `to_dataframe()` and `ncdump` do not.
  Tested with netCDF4 1.7.5 and xarray 2026.9.0; other readers were not tested. Real data can cross a bound: `ice_edge_distance` is
  limited to -5000 to 5000 km, and for a ship at 0 N, 10 E the distance to the ice edge of the Antarctic file of 28 November 2026
  is 6130 km.
- The four Copernicus Marine products have not been run end to end against the real Copernicus Marine service from this
  repository. They are tested against recorded and stubbed data only, and the weekly smoke test covers them only when the two
  account variables are set as repository secrets.
- The `erddap` and `influx` position adapters have been tested against stand-in servers only. The `openvdm` voyage adapter
  has been tested against a stand-in that answers like OpenVDM's `getCruiseID` service, not against a real OpenVDM server.
- Arctic pole hole: the Bremen Arctic file codes the cells round the North Pole (every cell within 95 km of it in the files of
  26 to 28 November 2026, up to 99 to 126 km at the far edge) 120, the code for land. A ship inside gets an empty
  `sea_ice_concentration_pct` and a positive `ice_edge_distance_km`, which reads as "outside the ice" although the ship is in pack
  ice (89.9 N 0 E gives +85.3 km). Do not use the sign of the distance within about 130 km of the pole; see `docs/products.md`.
- A CSV row that was cut off exactly at the end of a cell, so that it still has the right number of cells, cannot be detected.
  A row with too few or too many cells is left out of the NetCDF and InfluxDB output (with a warning) and never glued to the next
  row. The CSV file itself is not repaired.
- `run --now` with a time in the past writes today's values with a negative `product_age_days`. `--now` is for testing only.
- `run --voyage OTHER` for a voyage that is not the current one replaces the state file's list of Argo profiles and drifter
  observations already seen, so the next normal run lists them again as new rows. Use a separate state file for such a run.
- A state file that cannot be read is treated as lost without a message, and `check` ends with exit code 0 even when a data
  server did not answer (it prints `unreachable` for it).
- The wheel holds the program only. The source archive (`.tar.gz`) holds the program, `README.md`, `LICENSE`, `pyproject.toml` and the
  `tests/test_*.py` files, but **not** the rest of `tests/` (`conftest.py`, `fixtures/`, `golden/`), nor `docs/`, `examples/`,
  `CHANGELOG.md` or `CONTRIBUTING.md`. So `pytest tests` in an unpacked source archive does not run: it stops at collection
  with 4 errors (tested: `test_bremen`, `test_fake_ship`, `test_netcdf_real_data` and `test_sops` cannot import their helpers or find
  the documents). Run the tests from a clone of the repository, which holds everything.
