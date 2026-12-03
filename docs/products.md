# The ten products

Each product is switched on in the `products:` block of the configuration (see `docs/quickstart.md`). A product that is not
named there is not run. Setting `enabled: false` inside a product's block also switches it off.

None of these are ship measurements. Each row is a satellite, model, Argo or drifter value that was found for the
ship's position when the job ran. Every row says when the product is valid for (`product_valid_time_utc`, or
`product_valid_date` for sea ice), how old that was (`product_age_days`), and the `source`.

| Name | What | Account needed |
|---|---|---|
| `sea_ice` | Sea ice concentration and distance to the ice edge, University of Bremen AMSR2 | No |
| `sst_mur` | Sea surface temperature, MUR (NASA JPL), from NOAA CoastWatch | No |
| `chlorophyll_noaa20` | Chlorophyll-a, VIIRS NOAA-20, near real time, from NOAA CoastWatch | No |
| `argo` | Argo float profiles near the ship (temperature, salinity) | No |
| `argo_bgc` | Argo biogeochemical float profiles near the ship (oxygen, nitrate, pH, chlorophyll, backscatter, PAR) | No |
| `drifters` | Surface drifting buoys near the ship, NOAA OSMC | No |
| `currents_sea_level` | Sea level and geostrophic currents (altimetry), Copernicus Marine | Yes |
| `waves` | Significant wave height and direction (wave model), Copernicus Marine | Yes |
| `chlorophyll_copernicus` | Multi-sensor chlorophyll-a, near real time, Copernicus Marine | Yes |
| `sst_ostia` | Sea surface temperature and sea ice fraction, OSTIA, Copernicus Marine | Yes |

The four Copernicus products need a free Copernicus Marine account and the `copernicusmarine` package (see
`docs/quickstart.md`, step 5). **Tested end to end on 2026-11-29 on a ship's Linux computer with a real Copernicus Marine account (Python 3.12, `copernicusmarine` 2.5.2, ship position about 43 S 147 E, in port): all four products returned a row on two runs, and their values were the same as the older single-file script wrote for the same position.** Not yet tried: a position in the Southern Ocean (near ice or land, where empty values are expected), the Arctic, and other versions of `copernicusmarine`. The weekly live test on GitHub skips these four products, because it has no account. The test suite itself uses recorded and stubbed data (a stand-in dataset that the code reads in place of the real service). If one of them fails for you, the other products still run, and the error
is printed on the summary line.

## What the files look like

For a voyage called `MYVOYAGE01` and `output.folder` left at its default, the files are written to

```
<output.root>/MYVOYAGE01/satellite_and_argo_data/
    README.txt                                  written once; describes, and credits the sources of, every enabled product
    bremen_amsr2/sea_ice/sea_ice_<date>.csv
    noaa_coastwatch/sst_mur/sst_mur_<date>.csv
    noaa_coastwatch/chlorophyll_noaa20/chlorophyll_noaa20_<date>.csv
    argo/argo_profiles_nearby_<date>.csv
    argo/argo_profile_levels_nearby_<date>.csv
    argo/argo_bgc_profiles_nearby_<date>.csv
    argo/argo_bgc_profile_levels_nearby_<date>.csv
    noaa_osmc/drifters/drifters_nearby_<date>.csv
    copernicus_marine/sst_ostia/sst_ostia_<date>.csv
    copernicus_marine/chlorophyll_copernicus/chlorophyll_copernicus_<date>.csv
    copernicus_marine/currents_sea_level/currents_sea_level_<date>.csv
    copernicus_marine/waves/waves_<date>.csv
    netcdf/<product>_MYVOYAGE01.nc              only when NetCDF output is on (see "NetCDF files" below)
```

`<date>` is the UTC date of the run, `YYYY-MM-DD`. There is one CSV file per product per UTC day. A file is made when the first
row is written, so a product with nothing to write has no file. A new header line is written only when a file is new.

Rules that hold for every product:

- **Empty field = no value** (cloud, ice, no pass, product not yet published, the ship outside the grid). Nothing is
  interpolated, held forward or replaced by zero.
- All times are UTC. They are written `YYYY-MM-DDTHH:MM:SSZ`.
- Positions are decimal degrees, WGS84, north and east positive.
- The CSV files are the record. NetCDF files and InfluxDB points are built from them and can be rebuilt.
- The first four columns of the position-sampled products are always `run_time_utc` (when the job ran), `ship_time_utc` (the time of
  the ship position that was used), `ship_latitude` (degrees north) and `ship_longitude` (degrees east).

## Options

| Option | Products | Meaning | Default |
|---|---|---|---|
| `hemisphere` | `sea_ice` | `antarctic`, `arctic`, `both` or `none`. `both` uses the Antarctic grid for a ship south of the equator and the Arctic grid for a ship north of it; a ship at latitude exactly 0 gets the Arctic grid. `none` switches the product off. When the setting is left out, `antarctic` is used and `check` prints `sea_ice: hemisphere not set, using antarctic`; a ship in the Arctic needs `arctic` or `both`. | `antarctic` |
| `radius_km` | `argo`, `argo_bgc`, `drifters` | Search radius around the ship, in km. | 300 for Argo, 500 for drifters |
| `days` | `argo`, `argo_bgc` | How many days back to look for profiles. | 10 |

`radius_km` and `days` must be positive numbers. An option the product does not use (for example `days` on `drifters`) is an error, like any misspelled option: `- products.drifters.days is not a known setting (known: enabled, radius_km)`.

---

## `sea_ice`

- **Source:** University of Bremen, AMSR2 sea ice concentration, ASI algorithm, 3.125 km, daily GeoTIFF files, version 5.4
  (`https://data.seaice.uni-bremen.de/amsr2/`). Terms: see `docs/terms.md`.
- **What is sampled:** the concentration in the cell the ship is in, the mean of the 3 by 3 cells around it, and the distance to
  the ice edge. The ice edge is the nearest cell with a concentration of 15 % or more. The distance is negative inside the ice
  (then it is the distance to the nearest open-water cell).
- **Update lag:** the job takes the newest file of the last five days, starting from yesterday. On 29 November 2026 at
  06:08 UTC the newest file was for 27 November (`product_age_days` 2.26). Expect two days or so.
- **Reach of the grid:** the Antarctic grid is a square and reaches only to about 55 S at the middle of its edges. Where the ship is
  outside it (in the check run at 45 S, 100 E) the concentration is empty and the distance to the edge is still given. Where the
  ship is on land, or in the hole at the North Pole that the satellite cannot see (see "Limitation: the Arctic pole hole" below), the
  concentration is empty. For a ship that never goes near ice, leave the product out.
- **Files:** `bremen_amsr2/sea_ice/sea_ice_<date>.csv`. One row per run. The file that was downloaded is kept in `cache_dir` for seven days, then deleted; the tool deletes only its own downloads (`asi-AMSR2-*.tif` and their `.part` temporaries), so `cache_dir` may be a folder that holds other files. In InfluxDB the points carry the tag `dataset=asi-AMSR2-s3125-v5.4` for the Antarctic grid and `dataset=asi-AMSR2-n3125-v5.4` for a row read from the Arctic grid (its `source` ends `(Arctic grid)`).

| Column | Unit | Meaning |
|---|---|---|
| `run_time_utc`, `ship_time_utc`, `ship_latitude`, `ship_longitude` | UTC, UTC, degrees north, degrees east | as above |
| `product_valid_date` | date `YYYY-MM-DD` | the day of the Bremen file |
| `product_age_days` | days | run time minus the start of the valid date |
| `sea_ice_concentration_pct` | % | at the ship's cell, 0 to 100. Empty on land, outside the grid or in the pole hole |
| `sea_ice_concentration_3x3_mean_pct` | % | mean of the 3 by 3 cells around the ship (land cells left out) |
| `ice_edge_distance_km` | km | to the nearest ice-edge cell; negative inside the ice |
| `source` | text | `Bremen AMSR2 3.125 km v5.4`, or `... (Arctic grid)` |

A row from a real run at 60 S, 140 E: concentration 0, 3 by 3 mean 0, `ice_edge_distance_km` 432.8 (the ice edge was 433 km
away).

- **Limitation: the Arctic pole hole.** The satellite does not see the pole, and the Bremen Arctic file codes the cells round it
  120, the same code as land. In the daily files of 26, 27 and 28 November 2026 every cell within 95 km of the pole holds 120
  (the nearest other cell is 95 km away, and the block reaches 99 to 126 km at its far edge). A ship inside it gets an empty
  concentration (correct: there is none) **and a positive `ice_edge_distance_km`, which says "outside the ice" although the ship is
  in pack ice**: with the file of 28 November 2026, 89.9 N 0 E gives +85.3 km and 89.5 N 30 E gives +42.2 km, while 88.5 N 0 E, outside
  the hole, gives concentration 100 and -724.9 km. Do not use the sign of the distance for a ship within about 130 km of the North Pole.
  The tool does not change the value there. (Land has the same ambiguity, but a ship is rarely on land.)
- **Empty means:** no value for the ship's cell (see "Reach of the grid"). The distance can be empty too, if the grid holds no cell of the other kind.
- **NetCDF:** `sea_ice_<voyage>.nc`; see the table in "NetCDF files".

## `sst_mur`

- **Source:** MUR L4 sea surface temperature (`jplMURSST41`), 0.01 degree, daily, NASA JPL, served by NOAA CoastWatch ERDDAP
  (`https://coastwatch.pfeg.noaa.gov/erddap/`).
- **What is sampled:** the nearest cell, the mean of a box 0.1 degree on a side round the ship (121 cells), and the product's own
  sea ice fraction.
- **Update lag:** the newest day on the server. On 29 November 2026 at 06:08 UTC it was 27 November 09:00 UTC (`product_age_days` 1.88).
  The copy on the server can lag by a few days.
- **Files:** `noaa_coastwatch/sst_mur/sst_mur_<date>.csv`. One row per run.

| Column | Unit | Meaning |
|---|---|---|
| `run_time_utc`, `ship_time_utc`, `ship_latitude`, `ship_longitude` | | as above |
| `product_valid_time_utc` | UTC | the time of the product |
| `product_age_days` | days | run time minus the valid time |
| `sst_degC` | degrees Celsius | at the nearest cell |
| `sst_box_mean_degC` | degrees Celsius | mean of the box |
| `sea_ice_fraction` | 1 (0 to 1) | the product's sea ice area fraction at the nearest cell. Empty in the open-water run shown in the quickstart |
| `box_cells` | count | number of cells in the box that the server returned |
| `source` | text | `NOAA CoastWatch ERDDAP jplMURSST41 (MUR v4.1)` |

- **Empty means:** the product has no value at that cell.
- **CF names in NetCDF:** `sst` is `sea_surface_foundation_temperature`, as the server declares it. `sea_ice_fraction` is `sea_ice_area_fraction`.

## `chlorophyll_noaa20`

- **Source:** VIIRS NOAA-20 chlorophyll-a, near real time, daily, 4 km (`noaacwN20VIIRSchlaDaily`), NOAA NESDIS, served by NOAA CoastWatch ERDDAP (`https://coastwatch.noaa.gov/erddap/`).
  The dataset was `nesdisVHNnoaa20chlaDaily` on `coastwatch.pfeg.noaa.gov`; by 29 November 2026 that address answered
  302 to this one (the day the move was seen; when it began is not known). Rows and InfluxDB points written before the package
  changed carry the old name.
- **What is sampled:** the nearest cell, and the mean and the valid fraction of a box 0.2 degree on a side (the cells within 0.1 degree of the ship).
- **Update lag:** days to weeks. On 29 November 2026 the newest day on the server was 17 November (`product_age_days` 11.76).
  Cloud, low sun and ice leave most cells empty.
- **Files:** `noaa_coastwatch/chlorophyll_noaa20/chlorophyll_noaa20_<date>.csv`. One row per run.

| Column | Unit | Meaning |
|---|---|---|
| `run_time_utc`, `ship_time_utc`, `ship_latitude`, `ship_longitude` | | as above |
| `product_valid_time_utc` | UTC | the time of the product |
| `product_age_days` | days | run time minus the valid time |
| `chlor_a_mg_m3` | mg m-3 | at the nearest cell |
| `chlor_a_box_mean_mg_m3` | mg m-3 | mean of the box cells that have a value |
| `chlor_a_box_valid_fraction` | 1 (0 to 1) | the part of the box cells that have a value |
| `box_cells` | count | number of cells in the box |
| `source` | text | `NOAA CoastWatch ERDDAP noaacwN20VIIRSchlaDaily (VIIRS NOAA-20 NRT)` |

In the real run at 60 S, 140 E the nearest cell was empty, the box mean was 0.1619 and the valid fraction was 0.1 (about one cell in ten of the 42 cells had a value).
Do not treat an empty `chlor_a_mg_m3` next to a box mean as a fault: the nearest cell was simply cloudy.

- **CF names in NetCDF:** `chlor_a` is `mass_concentration_of_chlorophyll_in_sea_water`, as the server declares it.

## `argo`

- **Source:** Argo floats (core: pressure, temperature, salinity), from the Argo Global Data Assembly Centres, read through the
  Ifremer ERDDAP (`https://erddap.ifremer.fr/erddap/`, dataset `ArgoFloats`).
- **What is sampled:** every profile within `radius_km` (default 300) of the ship in the last `days` (default 10). A profile is
  listed **once**, the first time the job sees it. A new voyage starts the list again. Each run writes at most 40 new profiles;
  the rest follow in the next run. The search is a box round the ship (the longitude width grows with the cosine of the
  latitude, and from 70 degrees of latitude it is the exact width for a circle on a sphere); when the circle reaches 89.5 degrees of latitude or more (for example the ship at 87 N with the default radius) the
  whole longitude range is searched, and the great-circle distance to `radius_km` decides what is kept.
- **Update lag:** profiles reach the data centres within hours to a day or two. In a real run on 29 November 2026 the
  newest profile was 0.59 days old.
- **Files:**
  - `argo/argo_profiles_nearby_<date>.csv`: one row per profile.
  - `argo/argo_profile_levels_nearby_<date>.csv`: one row per level of each of those profiles, shallowest first. Join the two
    on `platform_number` and `cycle_number`.
  Argo and its biogeochemical version share the `argo` folder.
- **In InfluxDB:** the `argo_profiles` point also carries `temp_adjusted_degC` and `psal_adjusted_psu` (numbers, 3 decimals) and
  `temp_adjusted_qc` and `psal_adjusted_qc` (text flags), so a dashboard can show the adjusted value where there is one and the raw
  one where there is not. They are the adjusted values of the **same level** as the raw `temp_degC` and `psal_psu` (the shallowest level with a
  temperature, within 15 dbar). A real-time-mode float has no adjusted values, so the fields are left out of its point (never 0 and never
  empty text). The profile CSV does not have these four columns and its columns have not changed: the values are in the levels file
  (`temp_adjusted_degC` and the others, one row per level). `backfill` derives the same four fields from the levels file of the same
  profile (matched on `platform_number`, `cycle_number` and `profile_time_utc`), so a refilled point equals the one the run wrote; a profile
  with no rows in the levels file is refilled without them.

Profile file columns:

| Column | Unit | Meaning |
|---|---|---|
| `first_seen_utc` | UTC | when the job first saw the profile |
| `ship_time_utc`, `ship_latitude`, `ship_longitude` | | the ship position then |
| `platform_number` | text | the float's WMO number |
| `cycle_number` | integer | the float's profile (cycle) number |
| `profile_time_utc` | UTC | when the profile was taken |
| `profile_age_days` | days | first seen minus profile time |
| `profile_latitude`, `profile_longitude` | degrees north, degrees east | where the profile was taken |
| `distance_km` | km | from the ship to the profile when first seen |
| `platform_type`, `wmo_inst_type` | text | the float model and the WMO instrument type code |
| `data_mode` | `R`, `A` or `D` | `R` real time (not yet checked by experts), `A` adjusted in real time, `D` delayed mode (final) |
| `pres_dbar` | dbar | the pressure of the shallowest level that has a temperature, if it is within 15 dbar. Empty if the shallowest level is deeper |
| `temp_degC`, `temp_qc` | degrees Celsius, flag | temperature at that level, and its quality flag |
| `psal_psu`, `psal_qc` | practical salinity, flag | salinity at that level, and its quality flag |
| `source` | text | `Argo GDAC via Ifremer ERDDAP ArgoFloats` |

Level file columns: `platform_number`, `cycle_number`, `profile_time_utc`, `data_mode`, `pres_dbar`, `pres_qc`, `temp_degC`,
`temp_qc`, `psal_psu`, `psal_qc`, `pres_adjusted_dbar`, `pres_adjusted_qc`, `temp_adjusted_degC`, `temp_adjusted_qc`,
`psal_adjusted_psu`, `psal_adjusted_qc`. The values with no "adjusted" in the name are as the float reported them. The
adjusted values are the corrected ones, each with its own flag. Where the source has no adjusted value the field is empty.

- **Empty means:** the float reported no value, or the profile has none at that level. An empty flag goes with an empty value.
- **CF names in NetCDF:** `pres` is `sea_water_pressure`, `temp` is `sea_water_temperature`, `psal` is `sea_water_practical_salinity`, and the adjusted ones have the same names.

### The Argo quality flags (use them)

Each Argo value carries a flag written by the data centres or by the float's own tests. They are in the `_qc` columns.

| Flag | Meaning |
|---|---|
| 0 | not checked |
| 1 | good |
| 2 | probably good |
| 3 | probably bad (may be correctable) |
| 4 | bad |
| 5 | value changed |
| 6, 7 | not used |
| 8 | estimated or interpolated |
| 9 | missing |
| empty | no value |

**Use the flags. This tool copies the values and the flags unchanged and does not remove anything.** A safe default is to
keep only flags 1 and 2, and to prefer `D` (delayed mode, final) data to `R` (real time) data where you have the choice. A float's
sensor can fail, and then every value it reports is flagged 4. This happened in the run used for this page (29 November 2026):
float 1902045, profile 291, a `SOLO_II` float, reported salinity at all 1,011 of its levels flagged 4 (bad), including the
adjusted salinity, while its temperature at all those levels was flagged 1 (good). The same run's other float had its salinity
flagged 1 at all 997 levels. If you plot the first float's salinity without looking at `psal_qc` you plot values that the Argo
data centre has marked as bad.

## `argo_bgc`

- **Source:** Argo floats that carry biogeochemical sensors, from the Argo synthetic profile files, read through the Ifremer
  ERDDAP (dataset `ArgoFloats-synthetic-BGC`).
- **What is sampled and the lag:** as for `argo`. Each run writes at most 15 new profiles (they have many more levels and variables).
  Options: `radius_km`, `days`. This dataset has no `data_mode`.
- **Files:**
  - `argo/argo_bgc_profiles_nearby_<date>.csv`: one row per profile.
  - `argo/argo_bgc_profile_levels_nearby_<date>.csv`: one row per level.

Profile file columns: the same first block as `argo` (`first_seen_utc` to `wmo_inst_type`), then `pres_dbar`, `temp_degC`, `temp_qc`,
`psal_psu`, `psal_qc` (the shallowest level with a temperature, within 15 dbar), then one value and one flag for each sensor,
and `source`. Each sensor gives its **own** shallowest valid value in the top 15 dbar, which can be at a different depth from the
temperature (the depth of the temperature is `pres_dbar`).

| Value column | Unit | Flag column |
|---|---|---|
| `doxy_umol_kg` | micromole per kg (dissolved oxygen) | `doxy_qc` |
| `nitrate_umol_kg` | micromole per kg | `nitrate_qc` |
| `ph_total` | pH, total scale (no unit) | `ph_qc` |
| `chla_mg_m3` | mg m-3 (chlorophyll-a from fluorescence) | `chla_qc` |
| `bbp700_per_m` | m-1 (particle backscattering at 700 nm) | `bbp700_qc` |
| `downwelling_par_umol_quanta_m2_s` | micromole of quanta per m2 per second | `par_qc` |

Level file columns: `platform_number`, `cycle_number`, `profile_time_utc`, `pres_dbar`, `pres_qc`, `temp_degC`, `temp_qc`, `psal_psu`,
`psal_qc`, then the six value columns and six flag columns above.

**Use the flags here more than anywhere.** Near the surface the sensors are often flagged 3 or 4. The first profile in the
real run at 45 S, 100 E (float 5907157, cycle 34, 29 November 2026) had good temperature and salinity (flag 1) and good
backscatter (flag 1), but its oxygen, nitrate, pH and chlorophyll at 4.2 dbar were all flagged 3 (probably bad). Values with
flag 3 or 4 are in the file because they are in the source; they are not recommended for use.

- **Empty means:** the sensor is not on the float, or has no valid value in the top 15 dbar. The flag is empty too.
- **CF names in NetCDF:** see "NetCDF files" below.
- **Adjusted values, in InfluxDB only (live-only):** the `argo_bgc_profiles` point also carries, for each sensor, the adjusted value
  and the adjusted flag from the **same level** as that sensor's raw value (the sensor's shallowest valid level, within 15 dbar):
  `doxy_adjusted_umol_kg`, `nitrate_adjusted_umol_kg`, `ph_adjusted_total`, `chla_adjusted_mg_m3`, `bbp700_adjusted_per_m` and
  `downwelling_par_adjusted_umol_quanta_m2_s` (numbers) with `doxy_adjusted_qc`, `nitrate_adjusted_qc`, `ph_adjusted_qc`,
  `chla_adjusted_qc`, `bbp700_adjusted_qc` and `par_adjusted_qc` (text flags), plus `temp_adjusted_degC`, `psal_adjusted_psu`,
  `temp_adjusted_qc` and `psal_adjusted_qc` from the level of the temperature (`pres_dbar`). A sensor with no adjusted value (a
  float in real-time mode, or a sensor with no adjustment, which is often the case for pH) has the fields left out of the point:
  never 0 and never empty text. The run asks ERDDAP for the `<variable>_adjusted` and `<variable>_adjusted_qc` variables of
  `ArgoFloats-synthetic-BGC` for this.
  **These values are not in any file.** The two BGC CSV files and the NetCDF files have exactly the columns listed above and have not
  changed (the levels file gets its header once, when the day file is created, so a column added part way through a day would put
  longer rows under the old header). So `backfill` cannot rebuild them: a line it sends for a BGC profile has the raw fields only.
  InfluxDB merges the fields of two points with the same measurement, tags and time, so a `backfill` does not remove adjusted
  fields that a live run wrote, and a profile written before this change has none and cannot get them from the files.

## `drifters`

- **Source:** surface drifting buoys, from the Global Telecommunication System (GTS) as collected by NOAA OSMC
  (`https://osmc.noaa.gov/erddap/`, dataset `OSMC_flattened`).
- **What is sampled:** each run looks at the last 12 hours within `radius_km` (default 500) of the ship. The runs overlap on purpose, so one
  missed run loses nothing. An observation is written **once**, the first time it is seen. At most 20 buoys are checked per run.
  Near a pole (the circle reaches 89.5 degrees of latitude) the whole longitude range is searched, as for Argo.
- **Update lag:** hours. In the run at 45 S, 100 E on 29 November 2026 the newest observation was 2.1 hours old.
  Often no drifter is in range and nothing is written (no file).
- **Checks:** a position that would need a speed of more than 15 km an hour from the buoy's own recent track (the last 48 hours) is dropped
  and counted in the run's status. A temperature outside -2.5 to 40 degrees Celsius, or a pressure outside 850 to 1090 hPa, is left empty.
  The feed has **no quality flags** and the checks are only these two. Your own drifters cannot be told apart from the others in this feed.
- **Files:** `noaa_osmc/drifters/drifters_nearby_<date>.csv`. One row per observation.

| Column | Unit | Meaning |
|---|---|---|
| `first_seen_utc` | UTC | when the job first saw the observation |
| `ship_time_utc`, `ship_latitude`, `ship_longitude` | | the ship position then |
| `platform_code` | text | the buoy's WMO number |
| `obs_time_utc` | UTC | the time of the observation |
| `obs_age_hours` | hours | first seen minus observation time |
| `latitude`, `longitude` | degrees north, degrees east | where the buoy was |
| `distance_km` | km | from the ship when first seen |
| `observation_depth_m` | m | depth of the temperature observation (0 in the run shown) |
| `sst_degC` | degrees Celsius | sea surface temperature |
| `slp_hPa` | hPa | sea level pressure, on buoys with a barometer |
| `country` | text | the country the feed gives (`UNKNOWN` for many) |
| `source` | text | `NOAA OSMC ERDDAP OSMC_flattened (GTS drifting buoys)` |

- **Empty means:** the buoy did not report it, or the value failed the range check above.
- **CF names in NetCDF:** `sst` is `sea_water_temperature`, `slp` is `air_pressure_at_mean_sea_level`.

### How close is it to the ship: distance and lag (Argo and drifters)

An Argo profile or a drifter fix can be compared with a ship sensor only when it is close to the ship in space and in time
([what the matching study found](matching-study.md)). Every row says how close it is:

| Where | Distance | Lag |
|---|---|---|
| CSV rows (`argo`, `argo_bgc`, `drifters`) | `distance_km`: from the ship's position in the row (`ship_time_utc`, `ship_latitude`, `ship_longitude`) to the profile or fix | `profile_age_days` and `obs_age_hours`: the run's time minus the observation time |
| InfluxDB points (`argo_profiles`, `argo_bgc_profiles`, `drifters`) | `distance_km` | `lag_from_ship_hours`: the ship fix time (`ship_time_utc`) minus the observation time, in hours; **positive when the observation is older than the fix**, negative when it is later |

- The two lags differ by how old the ship fix was when the job ran: a live run accepts a fix up to 3 hours old (`max_age_hours`), so
  `lag_from_ship_hours` is the one to use against a ship sensor. It is worked out from two CSV columns (`ship_time_utc` and the observation
  time), so `backfill` gives the same value and the CSV files have no new column.
- The Argo levels points (`argo_levels`, `argo_bgc_levels`) have neither: join them to the profile point on `platform_number` and `cycle_number`.
- `lag_from_ship_hours` is new in the unreleased version: points written before it do not have it, until `backfill` is run again.

---

## The Copernicus Marine products

**These four need a free Copernicus Marine account. Tested end to end on 2026-11-29 on a ship's Linux computer with a real Copernicus Marine account (Python 3.12, `copernicusmarine` 2.5.2, ship position about 43 S 147 E, in port): all four products returned a row on two runs, and their values were the same as the older single-file script wrote for the same position. Not yet tried: a position in the Southern Ocean (near ice or land, where empty values are expected), the Arctic, and other versions of `copernicusmarine`. The weekly live test on GitHub skips these four products, because it has no account.** See `docs/quickstart.md`, step 5, to make the account. The tool opens each dataset lazily through the
`copernicusmarine` package, so only the part around the ship is downloaded (the download size is not counted in the summary
line). Each takes the nearest cell of a box 0.6 degrees on a side centred on the ship, and the newest time in its window that has a
value there. If no time in the window has a value (the nearest cell is land or ice), the row has the newest time and empty values.
A window with no time steps at all is an error, not a row. Update lag: not measured here; the datasets are "near real time" or
"analysis and forecast" products and the age is in every row.

### `currents_sea_level`

- **Source:** Copernicus Marine, `cmems_obs-sl_glo_phy-ssh_nrt_allsat-l4-duacs-0.125deg_P1D`: absolute dynamic topography, sea
  level anomaly and geostrophic currents from altimetry, 0.125 degree, daily, near real time. Window: the last 6 days.
- **Files:** `copernicus_marine/currents_sea_level/currents_sea_level_<date>.csv`.

| Column | Unit | Meaning |
|---|---|---|
| `product_valid_time_utc`, `product_age_days` | UTC, days | |
| `adt_m` | m | absolute dynamic topography |
| `sla_m` | m | sea level anomaly |
| `ugos_m_s`, `vgos_m_s` | m s-1 | geostrophic eastward and northward velocity |
| `geostrophic_speed_m_s` | m s-1 | `sqrt(ugos² + vgos²)` |
| `geostrophic_direction_to_deg` | degrees | the direction the water flows **toward**, clockwise from north |
| `source` | text | `Copernicus Marine <dataset>` |

CF names in NetCDF: `adt` `sea_surface_height_above_geoid`, `sla` `sea_surface_height_above_sea_level`, `ugos`
`surface_geostrophic_eastward_sea_water_velocity`, `vgos` `surface_geostrophic_northward_sea_water_velocity`.
Geostrophic currents are a large-scale, altimetry-derived estimate. They are not what a ship's ADCP measures.

### `waves`

- **Source:** Copernicus Marine, `cmems_mod_glo_wav_anfc_0.083deg_PT3H-i`: the global wave model, 0.083 degree, every 3 hours. **A model, not an observation.** Window: the last 12 hours.
- **Files:** `copernicus_marine/waves/waves_<date>.csv`.

| Column | Unit | Meaning |
|---|---|---|
| `product_valid_time_utc`, `product_age_days` | UTC, days | |
| `sig_wave_height_m` | m | significant wave height |
| `mean_wave_direction_from_deg` | degrees | the direction the waves come **from**, clockwise from north |
| `source` | text | `Copernicus Marine <dataset> (model)` |

CF names in NetCDF: `sig_wave_height` `sea_surface_wave_significant_height`, `mean_wave_direction_from`
`sea_surface_wave_from_direction`. Do not mix up the two direction columns: the current direction is "toward", the wave
direction is "from".

### `chlorophyll_copernicus`

- **Source:** Copernicus Marine, `cmems_obs-oc_glo_bgc-plankton_nrt_l3-multi-4km_P1D`: multi-sensor chlorophyll-a, near real time, daily, 4 km. Window: the last 10 days.
- **Files:** `copernicus_marine/chlorophyll_copernicus/chlorophyll_copernicus_<date>.csv`.

| Column | Unit | Meaning |
|---|---|---|
| `product_valid_time_utc`, `product_age_days` | UTC, days | |
| `chlor_a_mg_m3` | mg m-3 | at the nearest cell. Empty in cloud, in low sun and under ice |
| `source` | text | `Copernicus Marine <dataset> (multi-sensor)` |

CF name in NetCDF: `chlor_a` `mass_concentration_of_chlorophyll_a_in_sea_water`.

### `sst_ostia`

- **Source:** Copernicus Marine, `METOFFICE-GLO-SST-L4-NRT-OBS-SST-V2`: OSTIA sea surface temperature and sea ice fraction, daily. The dataset holds kelvin; the tool writes degrees Celsius. Window: the last 6 days.
- **Files:** `copernicus_marine/sst_ostia/sst_ostia_<date>.csv`.

| Column | Unit | Meaning |
|---|---|---|
| `product_valid_time_utc`, `product_age_days` | UTC, days | |
| `sst_degC` | degrees Celsius | at the nearest cell |
| `sea_ice_fraction` | 1 (0 to 1) | |
| `source` | text | `Copernicus Marine <dataset> (OSTIA)` |

CF names in NetCDF: `sst` `sea_surface_foundation_temperature`, `sea_ice_fraction` `sea_ice_area_fraction`.

---

## NetCDF files

The `netcdf` command (and `output.netcdf: true`, after each run) builds one NetCDF file per product, from the CSV files:
`<output.root>/<voyage>/<folder>/netcdf/<product>_<voyage>.nc`. They are **rebuilt**, never appended, and a file is written under a temporary
name and then renamed, so a reader never sees half a file. A product with no rows yet gets no file. The files follow CF-1.8 with
ACDD-1.3 global attributes (`title`, `summary`, `institution`, `creator_name`, `platform` (the last three from the `metadata:` block), `id` (the voyage),
`history`, `time_coverage_start`, `time_coverage_end`, `geospatial_*`, `featureType`). The summary says that these are not ship measurements.

Every variable has `units` and `long_name`. Empty CSV fields become the fill value (NaN for numbers, -1 for flags and integer
identifiers). Times are `seconds since 1970-01-01T00:00:00Z`.

**Valid ranges: the values are stored unchanged, but some readers hide them.** `valid_min` and `valid_max` are physical sanity
bounds written as attributes. Nothing is clipped, replaced or removed: a value outside the bounds is in the file exactly as it is in
the CSV file, and the CSV files always hold it. But the NetCDF convention says a value outside `valid_min`/`valid_max` is not valid,
and a reader that follows it shows the value as missing. After building a file the `netcdf` command prints a `warning:` line for each
variable that holds values outside its bounds (values flagged 3 or 4 are not counted), so you can see that this has happened.
What the readers do with a value outside the range (tested with netCDF4 1.7.5 and xarray 2026.9.0 on a file the tool built, and pinned by
`tests/test_netcdf_ranges.py`):

| Reader | A value outside the range | To read it as stored |
|---|---|---|
| `netCDF4.Dataset(path)` | shown as missing (a masked value, `--`) | `ds.set_auto_mask(False)` straight after opening, or `ds["name"].set_auto_mask(False)` for one variable |
| `xarray.open_dataset(path)` | shown as stored (xarray does not apply the range) | nothing to do (`mask_and_scale=False` gives the same values) |
| pandas, through `xarray.open_dataset(path).to_dataframe()` | shown as stored | nothing to do |
| `ncdump` | shown as stored | nothing to do |

Other readers (R, MATLAB, Panoply and so on) were not tested here; if yours follows the valid-range rule it will hide such values the
way `netCDF4` does, so look for its option to turn masking off.

The files are checked with the CF checker in the tests (no errors, no warnings).

### Position-sampled products

`sea_ice`, `sst_mur`, `chlorophyll_noaa20`, `sst_ostia`, `chlorophyll_copernicus`, `currents_sea_level`, `waves`. `featureType`
is `trajectory`. The dimension `obs` has one entry per run. These variables are on `obs`: `time` (the ship time of that run),
`latitude`, `longitude` (the ship), `product_valid_time`, `product_age_days`, `source` (text). `time` is a variable and not an
index on purpose: two runs can share a ship time, and an index must not repeat. `trajectory` holds the voyage ID. The product
variables:

| Product | CSV column | NetCDF variable | CF `standard_name` (none = no CF name used) |
|---|---|---|---|
| `sea_ice` | `sea_ice_concentration_pct` | `sea_ice_concentration` | `sea_ice_area_fraction` |
| | `sea_ice_concentration_3x3_mean_pct` | `sea_ice_concentration_3x3_mean` | none |
| | `ice_edge_distance_km` | `ice_edge_distance` | none |
| `sst_mur` | `sst_degC` | `sst` | `sea_surface_foundation_temperature` |
| | `sst_box_mean_degC` | `sst_box_mean` | none |
| | `sea_ice_fraction` | `sea_ice_fraction` | `sea_ice_area_fraction` |
| `chlorophyll_noaa20` | `chlor_a_mg_m3` | `chlor_a` | `mass_concentration_of_chlorophyll_in_sea_water` |
| | `chlor_a_box_mean_mg_m3` | `chlor_a_box_mean` | none |
| | `chlor_a_box_valid_fraction` | `chlor_a_box_valid_fraction` | none |
| `sst_ostia` | `sst_degC` | `sst` | `sea_surface_foundation_temperature` |
| | `sea_ice_fraction` | `sea_ice_fraction` | `sea_ice_area_fraction` |
| `chlorophyll_copernicus` | `chlor_a_mg_m3` | `chlor_a` | `mass_concentration_of_chlorophyll_a_in_sea_water` |
| `currents_sea_level` | `adt_m`, `sla_m` | `adt`, `sla` | `sea_surface_height_above_geoid`, `sea_surface_height_above_sea_level` |
| | `ugos_m_s`, `vgos_m_s` | `ugos`, `vgos` | `surface_geostrophic_eastward_sea_water_velocity`, `surface_geostrophic_northward_sea_water_velocity` |
| | `geostrophic_speed_m_s`, `geostrophic_direction_to_deg` | `geostrophic_speed`, `geostrophic_direction_to` | none |
| `waves` | `sig_wave_height_m` | `sig_wave_height` | `sea_surface_wave_significant_height` |
| | `mean_wave_direction_from_deg` | `mean_wave_direction_from` | `sea_surface_wave_from_direction` |

### Argo (`argo`, `argo_bgc`)

`featureType` is `profile`, stored as a CF contiguous ragged array: the dimension `profile` has one entry per profile, the
dimension `obs` holds every level of every profile in profile order, and `row_size` (with `sample_dimension = "obs"`) says how many levels
each profile has. Per profile: `profile_id` (`platform:cycle`), `time`, `latitude`, `longitude` (of the profile), `platform_number`,
`cycle_number`, `profile_age_days`, `distance_from_ship_km`, `ship_latitude`, `ship_longitude`, `first_seen_time`, `ship_time`,
`platform_type`, `wmo_inst_type`, `data_mode` (`argo` only), `source`, and `shallowest_<variable>` with `shallowest_<flag>`
for the values in the profile CSV. Per level (on `obs`):

| Variable | `standard_name` | Flag variable |
|---|---|---|
| `pres`, `pres_adjusted` (`argo` only) | `sea_water_pressure` | `pres_qc`, `pres_adjusted_qc` |
| `temp`, `temp_adjusted` | `sea_water_temperature` | `temp_qc`, `temp_adjusted_qc` |
| `psal`, `psal_adjusted` | `sea_water_practical_salinity` | `psal_qc`, `psal_adjusted_qc` |
| `doxy` (`argo_bgc` only) | `moles_of_oxygen_per_unit_mass_in_sea_water` | `doxy_qc` |
| `nitrate` | `moles_of_nitrate_per_unit_mass_in_sea_water` | `nitrate_qc` |
| `ph_total` | `sea_water_ph_reported_on_total_scale` | `ph_qc` |
| `chla` | `mass_concentration_of_chlorophyll_a_in_sea_water` | `chla_qc` |
| `bbp700` | none | `bbp700_qc` |
| `downwelling_par` | none | `par_qc` |

The flag variables are bytes with `flag_values` 0 to 9 and `flag_meanings`, and -1 where the CSV had no flag. Each value variable lists its flag in
`ancillary_variables`. Read the flags (see above). Level variables carry `coordinates = "time latitude longitude pres"`, with `pres` the vertical axis.

### Drifters (`drifters`)

`featureType` is `trajectory`, again a contiguous ragged array: the dimension `trajectory` has one entry per buoy (`trajectory_id` is the
`platform_code`, `country`, `row_size`), and `obs` holds the observations, buoy by buoy, in time order: `time`, `latitude`, `longitude`
(of the buoy), `first_seen_time`, `ship_time`, `sst`, `slp`, `distance_from_ship_km`, `observation_depth`, `obs_age`, `ship_latitude`, `ship_longitude`, `source`.
`sst` is `sea_water_temperature` and `slp` is `air_pressure_at_mean_sea_level`.
