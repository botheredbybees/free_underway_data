# SOP: Make the files for a voyage that is already over (history)

Who: Data officer (you type commands in a terminal; you need no Python knowledge)
Time: About 1 hour of your time for the first voyage, then the run itself: about 20 seconds for each day of the voyage without the Copernicus products, about 70 seconds with them

## Purpose

The scheduled job writes the files for the voyage the ship is on now. This SOP makes the same files, afterwards, for voyages that
were over before the tool was installed. For each sample time it takes the ship's position from a **track file**, asks each product
for the data as it was at that time, and writes it in exactly the layout of the live files, so everything that reads the live files
(ERDDAP, a merge, a dashboard) reads these too.

## When to use it

- A voyage finished before the tool was installed, and its folder has no `satellite_and_argo_data`.
- The tool was off for a stretch of a voyage and you want the days filled in.

Not for the voyage that is running now: leave that to the scheduled job.

## What you get, and what you do not

Every row ends its `source` text with `[backfilled]`, and each voyage's `satellite_and_argo_data` folder gets a `BACKFILLED.txt`
saying how the files were made. These are rows for **the data as it is now**, not as the ship had it then:

- Argo profiles have since been quality controlled, so a row can differ from what a live run would have written.
- A sample never uses data from after its own time. The daily products (MUR, VIIRS, and the daily Copernicus datasets) are used
  once they are a day old, about as old as they are on the ship, because a daily map is made from passes up to the end of its day.
  Argo, drifters and the wave model are used up to the sample time. A few real-time delays are not imitated (a product that reached the
  ship three days late was a day old here), so `product_age_days` is the same or shorter than it was on the ship.
- Each product keeps a limited archive. Where a provider has no data for a day, the tool skips that product for that day and says so:

| Product | Data exists from |
|---|---|
| `sea_ice`, `sst_mur`, `argo`, `argo_bgc`, `drifters` | The providers' archives start long before any voyage (sea ice maps for 2023, 2024 and 2025 were fetched to check) |
| `chlorophyll_noaa20` | 2021-08-26, but with gaps: some months have only a few days, and the row's `product_age_days` shows how old the product used is (it can be two weeks or more in a gappy month; empty values are normal in cloud) |
| `waves` | 2022-11-01 |
| `sst_ostia` | 2024-01-17 |
| `currents_sea_level` | 2024-07-01 |
| `chlorophyll_copernicus` | 2026-11-05 (about three weeks are kept, so for a past voyage nothing exists) |

The last four need the Copernicus account. The three start dates were read from the Copernicus Marine catalogue on 2026-11-29. If a
provider later extends an archive, add `--ignore-history-limits` to try the early days.

## For analysis: the field valid on the day (`--valid-on-day`)

By default a sample imitates the ship: a daily product is used once it is a day old. For an analysis (ice edge, wave residuals, comparing
a satellite value with a measurement) the field valid **on the sample's own UTC day** is better. Add `--valid-on-day`:

- **Six products are affected:** `sea_ice`, `sst_mur`, `chlorophyll_noaa20`, `sst_ostia`, `chlorophyll_copernicus` and `currents_sea_level`.
  Each takes the field whose valid date is the sample day, so a row's `product_age_days` is small (a field stamped at 00:00 UTC is half a day
  old at a 12:00 sample) and can describe data the ship did not have yet. Their rows end `[backfilled, valid-on-day]` in `source`.
- **A day with no field gives an empty row,** with the ship's position and the source, and the run says so ("no field valid on their day"). The
  tool never falls back to another day. A provider that does not answer is an error, as before, and is not taken for a day without data.
- **Not affected:** `waves`, the Argo products and `drifters` (as they were at the sample time), a live run, and `history` without the flag
  (its files are the same as before).
- Use a **new `--out-root`**. A folder made with the flag cannot be added to without it, nor the other way round: the run says so and does nothing.
- `BACKFILLED.txt` in the data folder says the flag was used.

## Before you start

| What | Notes |
|---|---|
| The tool, version 0.2.0 or newer | [Install](install.md) or [Update](update.md). `free-underway-data --version` tells you. |
| A **track file** for each voyage | A CSV with the header `time_utc,latitude,longitude`: one line for each hour of the voyage, the time in UTC like `2025-11-26T12:00:00Z`, the position in decimal degrees (east and north positive). Where it comes from is up to your ship: usually the merged one-minute file, one fix for each whole hour. Lines that are not a time and a valid position are ignored. |
| A configuration file | The one the scheduled job uses will do, but give `--out-root` a different folder from its `output.root` (that is refused). Only `products`, `metadata`, `accounts`, `skip_voyages`, `output.folder` and `output.netcdf` are read. The voyage and position settings are not used. |
| A folder with room to work in | Its own folder (this SOP uses `~/backfill/out`), **not** the folder with the voyages. Measured: three days of a voyage came to 1.1 MB (half of it Argo, half NetCDF), so a 70-day voyage is of the order of 25 MB. The sea ice maps it downloads as it goes (about 1 MB a day) are removed once they are a week older than the sample. |
| Optional: the Copernicus account | See [Credentials](credentials.md). Without it the four Copernicus products fail at every sample. Leave them out with `--products` if you have no account. |
| A decision: how often | One sample a day at 12:00 UTC is the default (`--every 24 --at-hour 12`). `--every 3` is a sample each three hours, like the live job, and takes eight times as long. |

## Steps

1. Check the version.

   ```bash
   free-underway-data --version
   ```

   ```
   0.2.0
   ```

   If it prints an older number, do [Update](update.md) first. The command `history` does not exist in older versions. (`backfill`, an older command, is a different thing: it sends existing CSV files to InfluxDB.)

2. Look at the track file of one voyage before you use it.

   ```bash
   head -3 ~/backfill/tracks/202526020.csv
   wc -l ~/backfill/tracks/202526020.csv
   ```

   ```
   time_utc,latitude,longitude
   2025-11-25T08:00:00Z,-43.252562,147.719461
   2025-11-25T09:00:00Z,-43.280081,148.025248
   1675 /home/ops/backfill/tracks/202526020.csv
   ```

   The file's name, without `.csv`, is the voyage ID, and it becomes the folder name. A voyage of 70 days has about 1,700 lines.
   A file that is not in this form is refused with the reason (a wrong header, or no usable line).

3. Ask for a **dry run** of one voyage. It reads the track and says what it would do; it fetches and writes nothing.

   ```bash
   free-underway-data history --config ~/free_underway_data.yaml --tracks ~/backfill/tracks --voyage 202526020 --out-root ~/backfill/out --dry-run
   ```

   ```
   free-underway-data 202526020: track 2025-11-25 to 2026-02-03 (1674 positions), 70 sample(s) every 24 h, writing under /home/ops/backfill/out/202526020/satellite_and_argo_data
     dry run: nothing fetched or written
   ```

   If the products you use include one whose data starts later than the voyage, a line says so here
   (`currents_sea_level: the provider has no data before 2024-07-01: skipped for the whole voyage`).

4. Try **three days** for real. This checks the position, the internet and the account before the long run.

   ```bash
   free-underway-data history --config ~/free_underway_data.yaml --tracks ~/backfill/tracks --voyage 202526020 --out-root ~/backfill/out --from 2025-11-26 --to 2025-11-28
   ```

   ```
   free-underway-data 202526020: track 2025-11-25 to 2026-02-03 (1674 positions), asked for 2025-11-26 to 2025-11-28, 3 sample(s) every 24 h, writing under /home/ops/backfill/out/202526020/satellite_and_argo_data
     2025-11-26 12:00Z  sea_ice ok: 1; sst_mur ok: 1; chlorophyll_noaa20 ok: 1; argo ok: 2601; argo_bgc ok: 0; drifters ok: 0
     2025-11-27 12:00Z  sea_ice ok: 1; sst_mur ok: 1; chlorophyll_noaa20 ok: 1; argo ok: 0; argo_bgc ok: 0; drifters ok: 0
     2025-11-28 12:00Z  sea_ice ok: 1; sst_mur ok: 1; chlorophyll_noaa20 ok: 1; argo ok: 2503; argo_bgc ok: 1111; drifters ok: 0
   free-underway-data 202526020: 18 product sample(s) written, 0 sample time(s) without a position, 0 failed
     netcdf ok: 5 file(s)
   ```

   (Measured: this took 62 seconds with the six products that need no account; the Copernicus products add about 12 seconds each, from the live job's timing. An Argo number such as `2601` counts rows: the
   profile rows and every level of each profile.)

5. Look at what was written.

   ```bash
   cat ~/backfill/out/202526020/satellite_and_argo_data/noaa_coastwatch/sst_mur/sst_mur_2025-11-27.csv
   cat ~/backfill/out/202526020/satellite_and_argo_data/BACKFILLED.txt
   ```

   Check that `ship_latitude` and `ship_longitude` are where the ship was, that `source` ends with `[backfilled]`, and that the
   values are plausible for the place and the season (the sea surface temperature off Tasmania in November is about 13 degrees).
   Empty values in `chlorophyll_noaa20` are normal (cloud). A `netcdf ... warning: N variable(s) have values outside their valid range` line is
   information, not a fault: real Argo sensors, for example the light sensor (`downwelling_par`) in the dark, report values outside the range the
   file declares, and the file keeps them as measured (seen on the 2023 voyage). If you still have the live files for a day the voyage overlaps, compare a
   row of each: the values should agree except the age columns and, for Argo, the quality flags.

6. Run the **whole voyage**. The same command without `--from` and `--to`. Start it where you can leave it (`screen`, or a terminal
   that stays open): it prints a line for each sample as it goes.

   ```bash
   free-underway-data history --config ~/free_underway_data.yaml --tracks ~/backfill/tracks --voyage 202526020 --out-root ~/backfill/out
   ```

   If it stops (the connection drops, the computer restarts, a provider is down), **run the same command again**. The samples that
   finished are remembered in `~/backfill/out/.history_state/<voyage>.json` and are not repeated; the failed ones are tried
   once more. A voyage is done when the last line says `0 failed`.

7. Do every voyage. Leave out `--voyage` to do all the track files in the folder, one after the other, in the order of their
   names. A voyage ID listed under `skip_voyages` in the configuration is left out in that case (name it with `--voyage` to do it
   anyway).

   ```bash
   free-underway-data history --config ~/free_underway_data.yaml --tracks ~/backfill/tracks --out-root ~/backfill/out
   ```

8. **Put the files into the voyage folders** only after you have looked at them, and only with the agreement of whoever looks after
   the voyage data (on a ship: a ticket, and a note in the handover journal). Copy so that nothing that is already there can be
   changed: `--ignore-existing` leaves a file that exists alone, and the NetCDF files are left out because they are rebuilt in the
   next step. Look at what it would do first (`--dry-run`), then run it for real.

   ```bash
   rsync -a --ignore-existing --exclude netcdf/ --dry-run --itemize-changes ~/backfill/out/202526020/satellite_and_argo_data/ /data/voyages/202526020/satellite_and_argo_data/
   rsync -a --ignore-existing --exclude netcdf/ ~/backfill/out/202526020/satellite_and_argo_data/ /data/voyages/202526020/satellite_and_argo_data/
   ```

   The first command lists lines starting `>f+++++++++` for each file it would add. A file that already exists is not listed.
   (Tested with `rsync` 3.2.7: a file that existed was left as it was.) If the shore keeps a copy of the voyage (a NAS, a bucket),
   add the same files there the same way, add-only.

9. **Rebuild the NetCDF files in the voyage folder** from the CSV files now there (this also covers any live days).

   ```bash
   free-underway-data netcdf --config ~/free_underway_data.yaml --voyage 202526020
   ```

   This reads `output.root` in the configuration, so it must be the folder with the voyages.

## Also send the points to InfluxDB (adjusted Argo BGC values)

The files hold the raw sensor values only. The adjusted Argo BGC values (oxygen, nitrate and the other sensors' `*_adjusted_*` fields
and their flags, and the adjusted temperature and salinity) are in no CSV, so `backfill` cannot send them. They reach InfluxDB only from a run that writes to
it. For a voyage that is already over, that is `history --influx`. It does everything `history` does, and also sends each sample's
points to InfluxDB as a live run does. It is off unless you ask, so a `history` run never touches InfluxDB by accident.

1. In the configuration, `output.influx.enabled` must be `true` (with `url` and `org`), and the token variable named by `token_env`
   (default `INFLUX_TOKEN`) must be set by the account file. Otherwise the command stops with exit 2 and says which is missing.
2. Use a **new** `--out-root`. A sample that an earlier run finished is not repeated, so a folder from an earlier run sends nothing.
3. Run it, for example for the BGC Argo product only:

   ```bash
   free-underway-data history --config ~/free_underway_data.yaml --tracks ~/backfill/tracks --voyage 202526020 --out-root ~/backfill/out_influx --products argo_bgc --influx
   ```

   The last line adds the number of points sent: `0 failed, 9277 InfluxDB point(s) written`. Points have the same measurement, tags and time as
   the ones already there, so they replace them with the added fields; nothing is duplicated.
4. If InfluxDB does not accept a write, the run stops (`stopped at ...: InfluxDB: error: ...`) and the next run reports that sample as
   unfinished, as for a full disk. Follow the table below.

## How to check it worked

- [ ] The last line of each voyage says `0 failed` (or you know why a product failed: see the table below).
- [ ] The rows' positions are on the voyage's track, and the values are plausible.
- [ ] Every row's `source` ends with `[backfilled]`, and `BACKFILLED.txt` is in the folder.
- [ ] A file that was in the voyage folder before is unchanged (`rsync` listed no change to it).
- [ ] The folder has the products you expected for the dates the providers cover (see the table in "What you get").

## If it goes wrong

| What you see | Meaning | What to do |
|---|---|---|
| `free-underway-data: configuration error: ... --every 5 must be ...` (exit 2) | An option is wrong. | Use 1, 2, 3, 4, 6, 8, 12, or a multiple of 24 for `--every`; a date like `2025-11-26` for `--from` and `--to`. |
| `the header must have the columns time_utc, latitude, longitude; missing: ...` | The track file does not have the expected header. | Make the header exactly `time_utc,latitude,longitude`. |
| `no usable position in the file` | Every line was left out: not a time, or not a position. | Look at the first lines (step 2). |
| `N sample time(s) without a position` | The track has a gap longer than 90 minutes at those times. | Normal for a gap in the logging. Those days have no row. |
| `skipped N sample(s) of waves (a file for that day is already there)` | The day file exists and was not made by this command (for example a live file). | Nothing: it was left alone on purpose. |
| `currents_sea_level: the provider has no data before 2024-07-01 ...` | The product has no archive for those days. | Nothing. `BACKFILLED.txt` lists it. |
| `chlorophyll_noaa20 error: ... no cells` for some days | The product has no day at all before the sample in the range asked for. | Normal in months with gaps. Run again later, or leave the days empty. |
| A Copernicus product fails at every sample | No account, a wrong password, or no internet. | [Credentials](credentials.md); check `COPERNICUSMARINE_SERVICE_USERNAME` is set by the file named in `accounts.env_file`. |
| `N sample(s) are unfinished: an earlier run stopped while writing them ...` (exit 1) | A run was killed, or the disk was full, while a product's file was being written, so that file may be incomplete or may already hold the rows. History does not guess: it tells you instead of skipping or repeating the sample. | Do what the message says: delete the voyage's folder and its state file under `.history_state`, then run the same command (a voyage takes minutes). |
| `N time(s) have no time zone. The times must be UTC and end in Z` | The track file's times do not say their time zone; read as the computer's local time they would be hours out. | Write the times like `2026-01-10T12:00:00Z`. |
| `--out-root ... is the folder the live job writes` (exit 2) | The output folder you named is the configuration's `output.root`. | Use a folder of your own and copy afterwards (step 8). |
| `left out, not named like a voyage ID` / `left out, listed under skip_voyages` | A file in the tracks folder is not named like a voyage, or the configuration says to skip the voyage. | Rename the file, or name the voyage with `--voyage` to do it anyway. |
| `another history run is already using ...; nothing done` | Another run of the same voyage is going, or died leaving the lock. | Wait for it. Locks go away when the process ends. |
| `--influx needs output.influx.enabled` / `--influx: the token variable ... is not set` (exit 2) | `--influx` was given but the configuration has InfluxDB off, or the token is not set. | Switch `output.influx.enabled` on, and check the account file sets the token variable. |
| `stopped at ...: InfluxDB: error: ...` | InfluxDB did not accept the points (down, wrong token, wrong bucket). The sample's files are written, its InfluxDB points are not. | Fix InfluxDB, then run the same command again: the sample is reported as unfinished (exit 1); follow the unfinished row above. |
| `stopped at 2025-12-03 12:00Z: cannot write to ...` | The folder is full or not writable. | Free space or fix the permissions, then run the same command again. |
| You want to do a voyage again from the start | | Delete `~/backfill/out/<voyage>` and `~/backfill/out/.history_state/<voyage>.json`, then run it. |
