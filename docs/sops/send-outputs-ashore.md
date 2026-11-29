# SOP: Send the outputs ashore

Who: Data officer
Time: 30 minutes to set up once; 5 minutes at the end of a voyage

## Purpose

Copy the finished files of a voyage to shore storage safely: only ever adding files, never moving or overwriting, with a check
afterwards that the copy matches.

## When to use it

- During a voyage, to keep shore storage up to date (a daily scheduled copy of the finished days).
- At the end of a voyage, for the last copy and the NetCDF files ([Voyage start and end](voyage-start-and-end.md)).

Not for publishing: a copy to shore storage is not publication, but see the warning in "Before you start".

## Before you start

You need:

- The finished voyage folder: `/data/voyages/MYVOYAGE01/satellite_and_argo_data` (this SOP copies only that folder, not the ship's own
  underway data next to it).
- A destination you have been told to use, and a way to reach it: an `rclone` remote, or an `ssh` login for `rsync`. Setting up
  the remote (`rclone config`) is **not tested here**: do it as your IT staff or the shore team describe.
- `rclone` (version noted in step 1) or `rsync`. Both were tested here against a **local folder as the destination**, because no
  shore server or bucket was available. The commands are the same for a real destination, with its name in place of the folder;
  **a real remote, an `ssh` destination and a real bandwidth limit over a satellite link were not tested here.** Test with
  `--dry-run` first (step 2) and with one small voyage.

**Warning about the destination.** Data under a shore path may be published by whoever runs that storage. Before you copy, ask
which prefix (folder) is **internal** and use only that one. These files are not ship measurements and have their own terms
([Publish derived data](publish-derived-data.md)). A path called `internal/` is not proof: ask.

Four rules this SOP follows, and why:

| Rule | Why |
|---|---|
| **Copy, never move** | The ship's copy is the record until the shore team confirms theirs. |
| **Add-only: `--ignore-existing`** | A file already on shore is never touched, so a rerun cannot overwrite what shore already took. |
| **Copy only finished days, until the voyage ends** | The tool appends rows to today's file (the UTC date) at every run. If today's file were copied now and `--ignore-existing` were used, shore would keep the early version for good. A day is finished once the UTC date has changed. |
| **Copy the NetCDF files only once, at the end** | The tool rebuilds them from the CSV files at every run, so they change all the time. |

Choose the tool:

| Choose | When |
|---|---|
| `rclone` (steps below) | The destination is a bucket (S3-style), a cloud drive or any remote that `rclone` knows. It is the one tested most. |
| `rsync` (step 8) | The destination is a computer you can reach with `ssh`, or a mounted folder. |

## Steps

1. Look at the `rclone` version. It matters for the next step.

   ```bash
   rclone version | head -n 1
   ```

   ```
   rclone v1.66.0
   ```

2. Understand why the command says `--ignore-existing` and not `--immutable`. Both seem to mean "do not change what is there". They
   are not the same. Tested with rclone 1.66.0, on a file that changed after it was copied:

   | Command | What it did to the changed file |
   |---|---|
   | `rclone copy --ignore-existing SRC DEST` | Left the shore copy alone (`There was nothing to transfer`) |
   | `rclone copy --immutable SRC DEST` (a folder) | Refused, `ERROR : a.csv: Source and destination exist but do not match: immutable file modified`, exit code 6 |
   | `rclone copyto --immutable SRC/a.csv DEST/a.csv` (**one file**) | **Replaced the shore copy**: `a.csv: Copied (replaced existing)` |
   | `rclone copy SRC DEST` (no flag) | Replaced the shore copy |

   So `--immutable` on a single file does not protect it (on 1.66.0). Use `--ignore-existing`. Other `rclone` versions may differ: if yours
   is not 1.66.0, test with two small files in a scratch folder before you trust it.

3. Make the script. Open a new file and type these lines. Change `DEST` to your destination, and `ROOT` if your voyages live elsewhere.

   ```bash
   nano ~/send_ashore.sh
   ```

   ```
   #!/bin/bash
   # Add-only copy of the finished days of one voyage's sidecar files to shore storage.
   # Safe to run as often as you like: a file that is already on shore is never touched.
   # Usage: send_ashore.sh VOYAGE_ID          (set ROOT and DEST below, or in the environment)
   set -eu
   ROOT=${ROOT:-/data/voyages}
   DEST=${DEST:-shore:example-bucket/internal/free_underway_data}
   VOYAGE=${1:?usage: send_ashore.sh VOYAGE_ID}
   TODAY=$(date -u +%F)
   SRC="$ROOT/$VOYAGE/satellite_and_argo_data"
   DST="$DEST/$VOYAGE/satellite_and_argo_data"
   SKIP=(--exclude "*_${TODAY}.csv" --exclude "netcdf/**")
   rclone copy "$SRC" "$DST" --ignore-existing "${SKIP[@]}" --bwlimit 50k --log-level NOTICE --stats-one-line --stats 1h
   rclone check "$SRC" "$DST" --one-way "${SKIP[@]}" --log-level NOTICE 2>&1 | grep -E "ERROR|differences found|matching files"
   ```

   Save (Ctrl+O, Enter, Ctrl+X) and make it runnable:

   ```bash
   chmod +x ~/send_ashore.sh
   ```

   What the lines do: `--exclude "*_${TODAY}.csv"` leaves out today's (UTC) day files; `--exclude "netcdf/**"` leaves out the NetCDF files;
   `--bwlimit 50k` limits the speed to about 50 kilobytes a second so the ship's link is not filled (a 690 KB file took 13 seconds
   at this setting here); the last line checks the copy.

4. Try it with `--dry-run` first. Put the option on the first `rclone` line temporarily, or run the copy by hand:

   ```bash
   rclone copy /data/voyages/MYVOYAGE01/satellite_and_argo_data shore:example-bucket/internal/free_underway_data/MYVOYAGE01/satellite_and_argo_data --ignore-existing --exclude "*_$(date -u +%F).csv" --exclude "netcdf/**" --dry-run -v
   ```

   ```
   NOTICE: noaa_coastwatch/sst_mur/sst_mur_2026-11-28.csv: Skipped copy as --dry-run is set (size 870)
   NOTICE: README.txt: Skipped copy as --dry-run is set (size 4.704Ki)
   NOTICE: argo/argo_profile_levels_nearby_2026-11-28.csv: Skipped copy as --dry-run is set (size 691.711Ki)
   ...
   ```

   Read the list. It must name only files of finished days, `README.txt`, and nothing from the ship's `underway` folder.

5. Run the script for real, with the voyage ID:

   ```bash
   ~/send_ashore.sh MYVOYAGE01
   ```

   ```
   NOTICE: Local file system at /shore/MYVOYAGE01/satellite_and_argo_data: 0 differences found
   NOTICE: Local file system at /shore/MYVOYAGE01/satellite_and_argo_data: 6 matching files
   ```

   (A real remote prints its own name in place of `Local file system at ...`. The copy itself prints nothing at this log level; to see
   each file copied, run the first `rclone` line with `-v`.) The exit code is 0 when the copy and the check both worked.

6. Run it again at once. It must copy nothing:

   ```bash
   ~/send_ashore.sh MYVOYAGE01
   ```

   ```
   NOTICE: Local file system at /shore/MYVOYAGE01/satellite_and_argo_data: 0 differences found
   NOTICE: Local file system at /shore/MYVOYAGE01/satellite_and_argo_data: 6 matching files
   ```

   Nothing was copied. (With `-v` on the first `rclone` line it says `INFO  : There was nothing to transfer`; that was seen.)

7. Schedule it once a day, after the UTC date has changed, for the voyage that is under way. In `crontab -e` (cron uses the
   computer's local time: pick a time after 00:00 UTC for you):

   ```
   47 1 * * * /home/ops/send_ashore.sh MYVOYAGE01 >> /home/ops/send_ashore.log 2>&1
   ```

   The voyage ID is written into this line, so **change it at every voyage** ([Voyage start and end](voyage-start-and-end.md)).
   The schedule syntax was checked by hand (valid fields); the line was not installed in a real crontab.

8. **Alternative: `rsync`** for an `ssh` destination or a mounted folder. Tested against a local folder; **an `ssh` destination was not
   tested here**:

   ```bash
   rsync -av --ignore-existing --exclude "*_$(date -u +%F).csv" --exclude "netcdf/" --bwlimit=50 /data/voyages/MYVOYAGE01/satellite_and_argo_data/ shore-user@shore-host:/shore/internal/MYVOYAGE01/satellite_and_argo_data/
   ```

   (`--bwlimit=50` is kilobytes a second. The slash after the first folder matters: it means "the contents of this folder". Put `--dry-run`
   after `-av` for a trial.) The first run lists every file it copies. A rerun lists none:

   ```
   sending incremental file list

   sent 528 bytes  received 18 bytes  1,092.00 bytes/sec
   total size is 718,021  speedup is 1,315.06
   ```

   To verify an `rsync` copy, compare checksums without copying (an empty answer means identical; tested):

   ```bash
   rsync -rcn --itemize-changes --exclude "*_$(date -u +%F).csv" --exclude "netcdf/" /data/voyages/MYVOYAGE01/satellite_and_argo_data/ shore-user@shore-host:/shore/internal/MYVOYAGE01/satellite_and_argo_data/
   ```

   A changed file shows up as a line like `>fcsT...... noaa_coastwatch/sst_mur/sst_mur_2026-11-28.csv`.

9. **At the end of the voyage** do the final copy by hand, after the last scheduled run and the final NetCDF build
   ([Voyage start and end](voyage-start-and-end.md)). Now nothing is being written, so today's files and the NetCDF files are finished
   and are copied as well. Still add-only:

   ```bash
   rclone copy /data/voyages/MYVOYAGE01/satellite_and_argo_data shore:example-bucket/internal/free_underway_data/MYVOYAGE01/satellite_and_argo_data --ignore-existing --bwlimit 50k -v
   ```

   ```
   INFO  : netcdf/sea_ice_MYVOYAGE01.nc: Copied (new)
   INFO  : netcdf/sst_mur_MYVOYAGE01.nc: Copied (new)
   INFO  : argo/argo_profiles_nearby_2026-11-29.csv: Copied (new)
   ...
   ```

   Then check the whole folder, with no excludes:

   ```bash
   rclone check /data/voyages/MYVOYAGE01/satellite_and_argo_data shore:example-bucket/internal/free_underway_data/MYVOYAGE01/satellite_and_argo_data --one-way
   ```

   ```
   NOTICE: Local file system at /shore/MYVOYAGE01/satellite_and_argo_data: 0 differences found
   NOTICE: Local file system at /shore/MYVOYAGE01/satellite_and_argo_data: 15 matching files
   ```

   `--one-way` means "every file on the ship is on shore and matches"; extra files on shore are not an error. Without it, one extra
   file on shore gave `1 errors while checking` and exit code 1 (tested). `rclone check` compares sizes and checksums where
   both ends support them (it said `Using md5 for hash comparisons` for local folders); for a bucket it may compare sizes only: **not
   tested here**, ask what your destination supports.

## How to check it worked

- [ ] The script ends with `0 differences found` and exit code 0 (`echo $?` straight after it).
- [ ] A second run copies nothing.
- [ ] The names on shore are the names on the ship: `rclone lsf -R <destination>` and `ls -R` give the same list for finished days.
- [ ] The shore team confirms they can see the voyage. Do not delete anything on the ship until they have (and you were asked to).

## If it goes wrong

| What you see | What to do | Where to look |
|---|---|---|
| `ERROR : ... error reading source root directory: directory not found` and exit 3 | The voyage ID is wrong, or `ROOT` is. `ls /data/voyages`. | the message |
| `1 differences found` / `Failed to check` | A file on shore differs from the ship's. Do not overwrite it. Read which file (`ERROR : <name>: sizes differ`). If it is a day file that was copied while it was still being written, tell the shore team; the ship's file is the complete one. | the lines above the summary |
| The copy is very slow, or the ship's link is full | Lower `--bwlimit` (for example `20k`), or run it at a quiet time. | `rclone ... -v` |
| `Failed to create file system for "shore:..."` or a login error | The remote is not set up or its login has expired. Ask whoever set it up. The password or key belongs in `rclone`'s own configuration, not in this script. | `rclone listremotes` |
| The script says `usage: send_ashore.sh VOYAGE_ID` | You forgot the voyage ID. | |
| Shore has an early version of a day file | It was copied while it was still being written (for example by hand without the `--exclude`). Ask the shore team to replace it, or copy the finished file to a new name next to it. Do not use `--ignore-existing` expecting it to update. | |
