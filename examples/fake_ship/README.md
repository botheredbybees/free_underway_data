# The fake ship

A walk-through that needs no ship, no account and no position file. The "ship" sits at a fixed point in the Southern Ocean
(60 S, 140 E) on a voyage called `FAKE01`. You need an internet connection, because the data are fetched for real.

Time: about five minutes. Download: about 1 MB for the first run (most of it is the sea ice map), a few tens of kilobytes after that.

## Before you start

You need `free-underway-data` installed (see `docs/quickstart.md`, steps 1 to 3). The install puts the command inside its
environment, so switch the environment on in this terminal first (the examples below assume the environment is `~/fud-venv`,
as in the install steps; repeat this in every new terminal):

```
source ~/fud-venv/bin/activate
```

Your prompt now starts with `(fud-venv)`. To check, type:

```
free-underway-data --version
```

Expected: `0.1.0` (or a later version number). If you get `command not found`, the environment is not switched on in this
terminal.

## Steps

1. Copy this folder to somewhere you can write, and go into the copy. The copy is where the output will go. (Run the `cp`
   from the repository folder, `~/free_underway_data` if you followed the install steps. If you are already inside
   `examples/fake_ship`, use `cp -r . ~/fake_ship` instead.)

   ```
   cd ~/free_underway_data
   cp -r examples/fake_ship ~/fake_ship
   cd ~/fake_ship
   ```

2. Make the voyage folder. The tool never makes it for you: a missing voyage folder means "this voyage has not started".

   ```
   mkdir -p out/FAKE01
   ```

3. Check the setup. Nothing is written.

   ```
   free-underway-data check --config config.yaml
   ```

   Expected (the time is the time now, UTC):

   ```
   free-underway-data check: voyage FAKE01, products sea_ice, sst_mur, chlorophyll_noaa20, argo, argo_bgc, drifters
     voyage folder ./out/FAKE01: exists
     state file ./state.json: its folder is writable
     position: -60.0000, 140.0000 at 2026-11-29 10:42Z
     sea_ice: ok
     sst_mur: ok
     chlorophyll_noaa20: ok
     argo: ok
     argo_bgc: ok
     drifters: ok
   ```

   If a line says `unreachable`, that source cannot be reached from your computer right now. The other products still work.

4. Fetch and print, but write nothing.

   ```
   free-underway-data run --config config.yaml --dry-run
   ```

   You see the rows each product would write (the product name, then its values; Argo prints a few rows and then
   `... N more row(s)`), and a summary line at the end that starts `free-underway-data FAKE01:`. In the summary each product
   should say `ok`. `argo_bgc ok: 0 row(s)` and `drifters ok: 0 row(s)` are normal: no biogeochemical float or drifter may
   be near this point in the last days. The numbers are different every day. This step already downloads the data, so the
   next step downloads much less than the first.

5. Run it for real. This writes the files.

   ```
   free-underway-data run --config config.yaml
   ```

   Expected: a summary line like this one (the numbers differ):

   ```
   free-underway-data FAKE01: sea_ice ok: 1 row(s); sst_mur ok: 1 row(s); chlorophyll_noaa20 ok: 1 row(s); argo ok: 2010 row(s); argo_bgc ok: 0 row(s); drifters ok: 0 row(s); netcdf ok: 4 file(s); downloaded 121 KB (not counting the Copernicus tool)
   ```

   The `argo` count is large because it counts every depth level of every float profile, not only the profiles.

6. Run it a second time straight away.

   ```
   free-underway-data run --config config.yaml
   ```

   Each position-sampled product (`sea_ice`, `sst_mur`, `chlorophyll_noaa20`) adds one more row. `argo` says
   `ok: 0 row(s)` this time, because a profile is listed once, when it is first seen.

7. Rebuild the NetCDF files from the CSV files. (`netcdf: true` in the config already built them after each run. This command
   rebuilds them, for example after you have corrected a CSV file.)

   ```
   free-underway-data netcdf --config config.yaml
   ```

   Expected:

   ```
   free-underway-data FAKE01: wrote 4 NetCDF file(s)
     ./out/FAKE01/satellite_and_argo_data/netcdf/sea_ice_FAKE01.nc
     ./out/FAKE01/satellite_and_argo_data/netcdf/sst_mur_FAKE01.nc
     ./out/FAKE01/satellite_and_argo_data/netcdf/chlorophyll_noaa20_FAKE01.nc
     ./out/FAKE01/satellite_and_argo_data/netcdf/argo_FAKE01.nc
   ```

   A product with no rows yet (here `argo_bgc` and `drifters`) gets no file.

## What to look at

```
find out -type f | sort
```

Expected:

```
out/FAKE01/satellite_and_argo_data/README.txt
out/FAKE01/satellite_and_argo_data/argo/argo_profile_levels_nearby_<date>.csv
out/FAKE01/satellite_and_argo_data/argo/argo_profiles_nearby_<date>.csv
out/FAKE01/satellite_and_argo_data/bremen_amsr2/sea_ice/sea_ice_<date>.csv
out/FAKE01/satellite_and_argo_data/netcdf/argo_FAKE01.nc
out/FAKE01/satellite_and_argo_data/netcdf/chlorophyll_noaa20_FAKE01.nc
out/FAKE01/satellite_and_argo_data/netcdf/sea_ice_FAKE01.nc
out/FAKE01/satellite_and_argo_data/netcdf/sst_mur_FAKE01.nc
out/FAKE01/satellite_and_argo_data/noaa_coastwatch/chlorophyll_noaa20/chlorophyll_noaa20_<date>.csv
out/FAKE01/satellite_and_argo_data/noaa_coastwatch/sst_mur/sst_mur_<date>.csv
```

(`<date>` is today's UTC date, `YYYY-MM-DD`.) Open these:

- `README.txt` explains every product, its columns and the Argo quality flags.
- `noaa_coastwatch/sst_mur/sst_mur_<date>.csv`: one row per run. Read `product_valid_time_utc` and `product_age_days`: the
  satellite value is a daily field from a day or two ago, not a measurement made now.
- `argo/argo_profiles_nearby_<date>.csv`: one row per float profile near the point. Look at `psal_qc`. A flag other than
  1 or 2 means do not trust that value.
- `noaa_coastwatch/chlorophyll_noaa20/chlorophyll_noaa20_<date>.csv`: empty fields mean no value (cloud, or no pass).

To start again from nothing, delete `out`, `state.json` and `cache`, then repeat from step 2.

To try the Arctic grid, change `latitude` in `config.yaml` to a positive number such as `75`. `hemisphere: both` then uses
the Arctic grid.

Nothing here is a ship measurement. See `docs/terms.md` for the terms of each source.
