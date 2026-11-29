# SOP: Start a voyage and end a voyage

Who: Data officer
Time: Start: 15 minutes. End: 45 minutes, plus the time the copy ashore takes.

## Purpose

Make sure a new voyage gets its own folder, its own name in the files, and fresh lists of Argo floats and drifters; and make sure
the end of a voyage leaves a complete, rebuilt, copied and archived set of files.

## When to use it

- A voyage is about to start, or has just started (Part A).
- A voyage has ended, or is about to (Part B).
- You must work on an old voyage's files (Part C).

## Before you start

What the tool does at a change of voyage, so that the steps make sense:

- It reads the voyage ID every run from the voyage source in the configuration ([Integrate with the ship's systems](integrate-with-ship-systems.md)).
- It writes into `<output.root>/<voyage ID>/satellite_and_argo_data/`, and **never creates the voyage folder**. A missing folder means
  "nothing to do yet" (exit code 0).
- When the voyage ID changes, it forgets which Argo profiles and drifter observations it has already listed, and lists the ones in range
  afresh into the new voyage's own folder. This happens by itself.
- It ignores any voyage named in `skip_voyages` (for example a port period): nothing is written, exit code 0.

Choose how the voyage ID changes on your ship:

| Your `voyage.source` | At the start of a voyage you must |
|---|---|
| `openvdm` or `command` | Nothing: the new ID appears when the ship's system changes it. Confirm with `check` (step 3). |
| `fixed` | Edit `id:` in the configuration file to the new voyage ID. Put it in quotes if it is only digits. |
| `date` | Nothing: one folder per UTC day; make the day's folder. |

## Steps

### Part A. Start of a voyage

1. Make sure the voyage folder exists. If the ship's data system makes it, wait until it has; if you make it by hand:

   ```bash
   mkdir -p /data/voyages/MYVOYAGE02
   ls -d /data/voyages/MYVOYAGE02
   ```

   ```
   /data/voyages/MYVOYAGE02
   ```

   The folder must be writable by the user that runs the schedule ([Integrate with the ship's systems](integrate-with-ship-systems.md), step 1).

2. If your source is `fixed`, change the voyage ID in the configuration:

   ```bash
   nano ~/free_underway_data.yaml
   ```

   Change the line `id:` under `voyage:`.

3. If the previous voyage was a port period or one you want left alone, add its ID to `skip_voyages` (a list) in the same file:

   ```
   skip_voyages: [PORTPERIOD01]
   ```

   Do this **only when that voyage no longer needs any `netcdf` or `backfill` work**: a skipped voyage is skipped by every command, not only by `run`
   (tested: `netcdf` and `backfill` both answer `this voyage is skipped (skip_voyages), nothing written`).

4. Check. The first line names the voyage the tool will use:

   ```bash
   ~/fud-venv/bin/free-underway-data check --config ~/free_underway_data.yaml
   ```

   ```
   free-underway-data check: voyage MYVOYAGE02, products sea_ice, sst_mur, chlorophyll_noaa20, argo, argo_bgc, drifters
     voyage folder /data/voyages/MYVOYAGE02: exists
     state file /home/ops/.local/state/free_underway_data/state.json: its folder is writable
     position: PROBLEM: cannot read /data/voyages/MYVOYAGE02/underway/merged_1min.csv: it does not exist yet
   ```

   A new voyage often has no position file for the first minutes or hours. `position: PROBLEM: ... does not exist yet` then is
   expected, and `check` exits with 1. A scheduled `run` in the same situation prints
   `nothing to do yet: cannot read ... it does not exist yet` and exits 0, which is not an error. Once the position file exists,
   check again.

5. Make the first run by hand and look at it:

   ```bash
   ~/fud-venv/bin/free-underway-data run --config ~/free_underway_data.yaml
   ```

   ```
   free-underway-data MYVOYAGE02: sea_ice ok: 1 row(s); sst_mur ok: 1 row(s); chlorophyll_noaa20 ok: 1 row(s); argo ok: 2010 row(s); argo_bgc ok: 0 row(s); drifters ok: 0 row(s); netcdf ok: 4 file(s); downloaded 120 KB (not counting the Copernicus tool)
   ```

   Argo lists the profiles in range afresh for the new voyage (a number like `2010 row(s)` for the first run is the profile levels).
   The summary line starts with the new voyage's name. (Tested: after a run for one voyage, a run for another voyage listed the Argo
   profiles in range again, into the other voyage's folder.)

6. Change the voyage ID in the shore copy command (`~/send_ashore.sh MYVOYAGE02` in `crontab -e`; [Send the outputs ashore](send-outputs-ashore.md), step 7).

7. Add a line to the voyage's handover or log book: the voyage ID, the tool version (`--version`), the products enabled, and who
   to ask.

### Part B. End of a voyage

8. Let the last scheduled run happen, or run one by hand. After the voyage ends the position stops being updated. Every later
   run then says `nothing written: newest position in ... is N h old (limit 3 h)` and exits 1, every three hours, until you stop the
   schedule. That is correct behaviour, not a fault. Stop it in step 14.

9. Build the NetCDF files once more from the CSV files (this is safe at any time: the files are rebuilt from the CSV files, never
   added to):

   ```bash
   ~/fud-venv/bin/free-underway-data netcdf --config ~/free_underway_data.yaml
   ```

   ```
   free-underway-data MYVOYAGE01: wrote 4 NetCDF file(s)
     /data/voyages/MYVOYAGE01/satellite_and_argo_data/netcdf/sea_ice_MYVOYAGE01.nc
     /data/voyages/MYVOYAGE01/satellite_and_argo_data/netcdf/sst_mur_MYVOYAGE01.nc
     /data/voyages/MYVOYAGE01/satellite_and_argo_data/netcdf/chlorophyll_noaa20_MYVOYAGE01.nc
     /data/voyages/MYVOYAGE01/satellite_and_argo_data/netcdf/argo_MYVOYAGE01.nc
   ```

   If the configuration names a different voyage than the one that ended, add `--voyage MYVOYAGE01`. Any `warning:` lines say a value is outside
   the range the file declares for it (it is stored unchanged, but a reader that honours the range, such as `netCDF4`, shows it as missing); see [Troubleshoot](troubleshoot.md).

10. If you use InfluxDB output, send the files' rows to the bucket once more, so the bucket holds everything. It is safe to repeat:
    a point with the same time and tags is overwritten by identical values.

    ```bash
    ~/fud-venv/bin/free-underway-data backfill --config ~/free_underway_data.yaml --voyage MYVOYAGE01 --dry-run
    ~/fud-venv/bin/free-underway-data backfill --config ~/free_underway_data.yaml --voyage MYVOYAGE01
    ```

    ```
    free-underway-data MYVOYAGE01: 2016 point(s) from /data/voyages/MYVOYAGE01/satellite_and_argo_data would be written
    free-underway-data MYVOYAGE01: 2016 point(s) from /data/voyages/MYVOYAGE01/satellite_and_argo_data written
    ```

    (Tested against a stand-in InfluxDB, not a real one.) With the token variable missing it says
    `influx backfill failed: the InfluxDB token variable INFLUX_TOKEN is not set` and exits 1.

11. Make a final listing, and keep it with the voyage's notes:

    ```bash
    find /data/voyages/MYVOYAGE01/satellite_and_argo_data -type f | sort > ~/MYVOYAGE01_satellite_files.txt
    wc -l ~/MYVOYAGE01_satellite_files.txt
    ```

    ```
    15 /home/ops/MYVOYAGE01_satellite_files.txt
    ```

12. Do the final copy ashore (step 9 of [Send the outputs ashore](send-outputs-ashore.md)), then the check. Wait for the shore team to confirm.

13. Read through the CSV files for problems that were noted (Argo flags, drifter notes) and write the summary of the voyage's data in the
    voyage report. Remember what these files are: not ship measurements ([Publish derived data](publish-derived-data.md)).

14. Stop the schedule if no new voyage follows soon (`crontab -e`, put `#` in front of the line; [Roll back and uninstall](rollback-and-uninstall.md),
    Part B), and stop the daily copy of the ended voyage.

15. Archive: keep the voyage folder as it is. The state file does not need to be saved for an ended voyage (the next voyage starts its
    lists afresh).

### Part C. Working on an old voyage

16. `--voyage` names a voyage other than the current one. It works for `netcdf` and `backfill`, which only read the files that
    exist:

    ```bash
    ~/fud-venv/bin/free-underway-data netcdf --config ~/free_underway_data.yaml --voyage OLDVOYAGE
    ```

    ```
    free-underway-data OLDVOYAGE: wrote 4 NetCDF file(s)
    ...
    ```

17. **Do not use `run --voyage OLDVOYAGE` to "redo" an old voyage.** Two things, both tested:

    - **The values are not historical.** `run` always fetches the newest values that exist now. The `--now` option only changes the
      clock that the tool uses for the position's age and the run time in the row. A test with `--voyage OLDVOYAGE --now 2026-11-20T12:05:00Z` wrote
      a row with a `product_valid_time_utc` of 2026-11-27 and a **negative** `product_age_days` of `-6.87`: today's sea surface
      temperature, labelled with the old date. That is wrong data for that voyage. `--now` is for testing only.
    - **It upsets the current voyage's state.** A run for a different voyage replaces the state file's list of seen Argo profiles. The next
      normal run for the current voyage then lists the Argo profiles in range again as new rows (tested: 2010 rows again). If you must
      run for another voyage, give it a copy of the configuration with its own `state_file` and `cache_dir`.

    If the old voyage's files are missing or wrong, the data cannot be recreated for the past (the sources serve the newest values, and
    Argo only the last `days`); say so in the voyage report and ask the shore team for their copy.

## How to check it worked

Start:

- [ ] `check` names the new voyage, finds its folder, and (once the position file exists) shows a recent position.
- [ ] The first real run's summary line starts with the new voyage's name; new files appear in the new folder, none in the old one.
- [ ] The old voyage's folder gets no new files.

End:

- [ ] The `netcdf` command wrote one file per product that has data.
- [ ] The shore copy shows `0 differences found`.
- [ ] The schedule is stopped or points at the next voyage.

## If it goes wrong

| What you see | What to do | Where to look |
|---|---|---|
| New files appear in the **old** voyage's folder | The voyage source still gives the old ID. `fixed`: you did not edit the `id`. `openvdm`/`command`: the ship's system did not change yet. | `check` |
| `nothing to do yet: ... does not exist; not creating it` after the voyage began | The voyage folder is not there under that name. Check the spelling and `output.root`; make the folder only if you are sure of the name. | `check` |
| `... is not a voyage ID (letters, digits and underscore only)` | The ID has a dash, space or dot. Fix the source of the ID. | the message |
| `this voyage is skipped (skip_voyages), nothing written` | The voyage is in `skip_voyages`. Take it out if you need `run`, `netcdf` or `backfill` for it. | the configuration |
| Argo rows appear twice in a day file | The state was reset (a run for another voyage, or the state file was deleted). The NetCDF files keep one copy. | [Recover and rebuild](recover-and-rebuild.md) |
| `no data yet, no NetCDF files written` | No product has any rows in that voyage folder yet. | `ls` the CSV files |
