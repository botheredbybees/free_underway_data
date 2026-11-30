# SOP: Recover and rebuild after a lost or damaged file

Who: Data officer
Time: 10 to 30 minutes for each case

## Purpose

Put things right after the state file, a NetCDF file, an InfluxDB bucket or a CSV day file was lost or damaged, using only what is
still on the ship: the CSV files are the record, and everything else can be rebuilt from them.

## When to use it

| What happened | Go to |
|---|---|
| The state file was deleted, or the disk was changed, or a run for another voyage used the live state file | Case 1 |
| A NetCDF file is missing, damaged or out of date | Case 2 |
| The InfluxDB bucket was lost, emptied or never filled | Case 3 |
| A CSV day file has a damaged line, a half-written last line, or is empty | Case 4 |
| The computer was switched off during a run | Case 4 (it is the likely result) |

## Before you start

Know the layers. From the most to the least precious:

| Layer | Where | Can it be rebuilt? |
|---|---|---|
| **CSV day files** | `/data/voyages/MYVOYAGE01/satellite_and_argo_data/<source>/<product>/<product>_<date>.csv` | **No.** They are the record. Sources serve only recent values (a day or a few; Argo the last 10 days; drifters the last 12 hours), so a lost day cannot be fetched again. Protect them by sending them ashore every day ([Send the outputs ashore](send-outputs-ashore.md)). |
| The state file | `state_file` (default `~/.local/state/free_underway_data/state.json`) | Only partly: it can be recreated empty, with the effect described in Case 1. Prevent the loss with a backup. |
| NetCDF files | `.../satellite_and_argo_data/netcdf/` | **Yes**, completely, from the CSV files. |
| InfluxDB points | the bucket | **Yes**, completely, from the CSV files. |
| `README.txt` | `.../satellite_and_argo_data/README.txt` | It is written once when missing; delete it and the next run writes a fresh one. |

Safe rules: back up before you edit; keep the backup **outside** the voyage folder (a stray file named like a data file there could be
read by the NetCDF builder); change one thing at a time; check after each.

## Steps

### Case 1. The state file is lost

What the state file holds: which Argo profiles and drifter observations were already listed, and the last result of each product.

1. Understand what repeats. Tested: after the state file was deleted, the next run printed `argo ok: 2010 row(s)` where the run
   before it printed `argo ok: 0 row(s)`. **Every Argo profile (and BGC profile, and drifter observation) in range is listed
   again as new rows in the CSV files, with the same data**, a new `first_seen_utc` and a new set of levels:

   ```
   first_seen_utc       platform_number  cycle_number
   2026-11-29T06:41:49Z 1902045          291
   2026-11-29T06:41:49Z 7900931          335
   2026-11-29T06:44:32Z 1902045          291      <- the same profile again, after the state was lost
   2026-11-29T06:44:32Z 7900931          335
   ```

   The position-sampled products (sea ice, MUR, chlorophyll) are not affected: they write a new row every run in any case. The
   NetCDF builder keeps **one copy** of a repeated profile or observation (tested: 2 profiles and 2008 levels before and after
   rebuilding). Drifter observations repeat the same way (by the same mechanism; no drifter was in range at the test position,
   so this was not seen here).

   A state file that is **damaged** (cut short, not valid text) is treated as lost, without a message (tested): the next run starts
   from nothing and the same repeats appear.

2. **Prevent it.** Keep a copy of the state file made every day, by cron. Add this line in `crontab -e` (a copy replaces the last copy):

   ```
   5 0 * * * cp /home/ops/.local/state/free_underway_data/state.json /home/ops/.local/state/free_underway_data/state.json.bak
   ```

   (The schedule fields were checked by hand; the line was not installed. The `cp` itself was run.) If the computer also loses the
   backup, nothing more can be done: see step 5.

3. **If the state file is gone and you have the copy, put it back before the next run:**

   ```bash
   cp ~/.local/state/free_underway_data/state.json.bak ~/.local/state/free_underway_data/state.json
   ```

   Tested: after restoring the copy the next run printed `argo ok: 0 row(s)` again, and no repeats were written. Profiles listed after
   the copy was made (up to a day) will be listed once more; that is a few rows, not a flood.

4. If the next run has already happened without it (the repeats are in the files), leave the repeated rows alone. They are the same data,
   marked by the later `first_seen_utc`, and the NetCDF files hold one copy. Tell the people who use the CSV files. To see what repeats
   in a day's profile file (`platform_number` and `cycle_number` are columns 5 and 6; a count above 1 is a repeat):

   ```bash
   cut -d, -f5,6 /data/voyages/MYVOYAGE01/satellite_and_argo_data/argo/argo_profiles_nearby_2026-11-29.csv | sort | uniq -c | awk '$1>1'
   ```

   ```
         5 1902045,291
         5 7900931,335
   ```

   (The first line of the file is the header; it is counted once and is not a repeat. Here each profile was listed five times
   because the test deleted the state file several times.) Do not delete rows by hand unless you were asked to: editing the record is
   a decision for you and the maintainers together.

5. If no copy exists, do nothing more. Start the next run normally. The state file is made again by the next real run.

### Case 2. A NetCDF file is lost or damaged

6. Delete the damaged file (or leave a missing one missing), then rebuild:

   ```bash
   rm /data/voyages/MYVOYAGE01/satellite_and_argo_data/netcdf/sst_mur_MYVOYAGE01.nc
   ~/fud-venv/bin/free-underway-data netcdf --config ~/free_underway_data.yaml
   ```

   ```
   free-underway-data MYVOYAGE01: wrote 4 NetCDF file(s)
     /data/voyages/MYVOYAGE01/satellite_and_argo_data/netcdf/sea_ice_MYVOYAGE01.nc
     /data/voyages/MYVOYAGE01/satellite_and_argo_data/netcdf/sst_mur_MYVOYAGE01.nc
     /data/voyages/MYVOYAGE01/satellite_and_argo_data/netcdf/chlorophyll_noaa20_MYVOYAGE01.nc
     /data/voyages/MYVOYAGE01/satellite_and_argo_data/netcdf/argo_MYVOYAGE01.nc
   ```

   The files are rebuilt from the CSV files each time, never added to. To rebuild one product only:

   ```bash
   ~/fud-venv/bin/free-underway-data netcdf --config ~/free_underway_data.yaml --products sst_mur
   ```

   ```
   free-underway-data MYVOYAGE01: wrote 1 NetCDF file(s)
     /data/voyages/MYVOYAGE01/satellite_and_argo_data/netcdf/sst_mur_MYVOYAGE01.nc
   ```

   A NetCDF file is written under a temporary name and renamed when complete, so a reader never sees a half-written one.

7. If the shore team already holds the old file, do not overwrite theirs: the add-only copy leaves it alone, so tell them the rebuilt
   file is the one to use ([Send the outputs ashore](send-outputs-ashore.md)).

### Case 3. The InfluxDB bucket is lost

8. Make the bucket again in InfluxDB with the same name (`satellite_context` by default), and make sure the token may write to it
   ([Credentials](credentials.md)). **Not tested here with a real InfluxDB**; the steps below were run against a stand-in server.

9. Count first, writing nothing:

   ```bash
   ~/fud-venv/bin/free-underway-data backfill --config ~/free_underway_data.yaml --dry-run
   ```

   ```
   free-underway-data MYVOYAGE01: 2016 point(s) from /data/voyages/MYVOYAGE01/satellite_and_argo_data would be written
   ```

10. Send them:

    ```bash
    ~/fud-venv/bin/free-underway-data backfill --config ~/free_underway_data.yaml
    ```

    ```
    free-underway-data MYVOYAGE01: 2016 point(s) from /data/voyages/MYVOYAGE01/satellite_and_argo_data written
    ```

    `backfill` reads every day file of the voyage and sends it. Repeating it is harmless: a point with the same name, tags and time is replaced by
    identical values. One exception: the adjusted values of the `argo_bgc_profiles` points (`doxy_adjusted_umol_kg` and the others, see
    [Products](../products.md)) are written by a live run only and are in no CSV, so `backfill` cannot rebuild them; it sends those points with the raw
    fields only, and does not remove adjusted fields that a live run already wrote. For an older voyage add `--voyage OLDVOYAGE` (unless it is in `skip_voyages`). If the token is missing: `influx backfill failed:
    the InfluxDB token variable INFLUX_TOKEN is not set`; if InfluxDB is not enabled in the configuration: `influx backfill failed: InfluxDB output is not
    enabled (output.influx.enabled)`; if the server refuses: `influx backfill failed: http://... bucket satellite_context: HTTP 401: ...`. All exit 1.

### Case 4. A CSV day file is damaged, or half written

What a switched-off computer can leave: a day file whose last line stops half way, with no end-of-line. Tested results:

| State of the file | What happens |
|---|---|
| The last line stops half way, inside a number | The line has fewer fields than the header, so `netcdf` and the InfluxDB `backfill` **leave it out and say so**: `warning: sst_mur: 1 malformed CSV row(s) skipped` from the `netcdf` command, `; warning: 1 malformed CSV row(s) skipped` at the end of a run's `netcdf ok: ...` result and of a `backfill` line, and the NetCDF file's global attribute `comment` reads `1 malformed CSV row(s) were left out` (tested). A cut that happens to leave the right number of fields (inside the last text field, for example `source`) cannot be seen this way: see step 11 |
| The last line stops half way, then the next scheduled run | The run first ends the half line with a line break, then writes its row on a new line, so the two never glue together. The half line stays in the file, broken, on its own line, and is skipped with the warning above until you remove it (steps 11 to 13) |
| A word where a number goes | `netcdf error: ValueError: could not convert string to float: 'abc'`, exit 0 for a run, Python error text for the `netcdf` command (the right number of fields, so it is not skipped) |
| The header line is missing | A `Traceback` ending `KeyError: 'ship_time_utc'` |
| The file is empty | `no data yet, no NetCDF files written`: no harm |

11. Find the damaged lines. Every line must have as many fields as the header. This prints the ones that do not (it looks at one file):

    ```bash
    awk -F, 'NR==1{n=NF} NF!=n{print FILENAME": line "NR" has "NF" fields, the header has "n}' /data/voyages/MYVOYAGE01/satellite_and_argo_data/noaa_coastwatch/sst_mur/sst_mur_2026-11-29.csv
    ```

    ```
    /data/voyages/MYVOYAGE01/satellite_and_argo_data/noaa_coastwatch/sst_mur/sst_mur_2026-11-29.csv: line 6 has 7 fields, the header has 11
    ```

    To look at every day file of the voyage at once (no output means all are fine):

    ```bash
    find /data/voyages/MYVOYAGE01/satellite_and_argo_data -name '*.csv' -exec awk -F, 'NR==1{n=NF} NF!=n{print FILENAME": line "NR" has "NF" fields, the header has "n}' {} \;
    ```

    This counts commas, so a text field with a comma inside quotes would be reported wrongly: look at the line before you decide.
    A half-written line that happens to have the right number of fields is not found this way: look at the last line of a file
    after any power cut (`tail -n 2 <file>`) and see whether it ends in a complete `source` text such as `(MUR v4.1)`.

12. Make a copy outside the voyage folder, then remove the damaged line. For line 6 of the file above:

    ```bash
    cp /data/voyages/MYVOYAGE01/satellite_and_argo_data/noaa_coastwatch/sst_mur/sst_mur_2026-11-29.csv ~/sst_mur_2026-11-29.csv.damaged
    sed -i '6d' /data/voyages/MYVOYAGE01/satellite_and_argo_data/noaa_coastwatch/sst_mur/sst_mur_2026-11-29.csv
    ```

    A half line is one row that was never complete, and the later runs' rows are on lines of their own, so removing it loses only that row; a run's rows are
    for one moment and the next scheduled run writes a new one, so one lost row is a gap of three hours, not more. Say so in the
    voyage report. (A file damaged by an older version may still hold a glued line, two rows on one line: remove it the same way.) Missing header: copy the first line from another day's file of the same product. A file that is empty: leave it, or delete it.

13. Check again with the `awk` command of step 11: it must print nothing.

14. Rebuild the NetCDF files, and, if you use InfluxDB, send the corrected rows:

    ```bash
    ~/fud-venv/bin/free-underway-data netcdf --config ~/free_underway_data.yaml --products sst_mur
    ~/fud-venv/bin/free-underway-data backfill --config ~/free_underway_data.yaml
    ```

    ```
    free-underway-data MYVOYAGE01: wrote 1 NetCDF file(s)
      /data/voyages/MYVOYAGE01/satellite_and_argo_data/netcdf/sst_mur_MYVOYAGE01.nc
    free-underway-data MYVOYAGE01: 2016 point(s) from /data/voyages/MYVOYAGE01/satellite_and_argo_data written
    ```

    (Tested: after removing the damaged line, the NetCDF file built without complaint. `backfill` with a damaged file: a half
    line may have been sent to InfluxDB as a wrong value before; points are replaced by the same time and tags, but a point sent from a
    line that has since been removed is not removed from the bucket. If that matters, delete the time range in InfluxDB and run `backfill` again.)

15. Tell the shore team which file was corrected, if an earlier copy of it was sent ([Send the outputs ashore](send-outputs-ashore.md)):
    the add-only copy will not replace theirs.

## How to check it worked

- [ ] The next scheduled run says `exit 0` with no `error`.
- [ ] `awk` (step 11) prints nothing for every CSV file.
- [ ] `netcdf` writes a file for every product that has rows, and no `ValueError`.
- [ ] With the state restored: the run after it says `argo ok: 0 row(s)` (not a long list).
- [ ] InfluxDB (if used): the dry run and the real `backfill` give the same number, and the data is in the dashboard.

## If it goes wrong

| What you see | What to do | Where to look |
|---|---|---|
| `netcdf error: ValueError: could not convert string to float: ...` | A CSV value or line is damaged. Case 4, step 11. The text after `float:` shows the bad piece. | the line quoted in the message: `grep -n '<the piece>' <file>` |
| A Python `Traceback` ending `KeyError: ...` | A day file has no header line, or a changed header. Case 4. | `head -n 1 <file>` against another day's file |
| `free_underway_data[netcdf]: the netCDF4 package is not installed` | The NetCDF writer is not installed. `~/fud-venv/bin/pip install "$HOME/free_underway_data[netcdf]"`. | [Install](install.md) |
| After restoring the state the run still lists everything again | The copy was old, or not the state file of this configuration. Check `state_file` in the configuration; look at the date of the copy (`ls -l`). | `ls -l` |
| You deleted a day file | It cannot be recreated. Ask the shore team for the copy ([Send the outputs ashore](send-outputs-ashore.md)); copy it back with `rclone copy` in the other direction, into the same name. | the shore storage |
| You are not sure what is damaged | Stop editing. Copy the whole `satellite_and_argo_data` folder to a safe place (`cp -r`), then ask. | |
