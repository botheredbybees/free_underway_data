# SOP: Roll back to the previous version, stop the schedule, or uninstall

Who: Data officer
Time: Roll back: 10 minutes. Stop: 2 minutes. Uninstall: 10 minutes.

## Purpose

Three separate jobs, each with its own part below:

- **A. Roll back** to the version that worked before an [update](update.md).
- **B. Stop** the scheduled runs, without removing anything.
- **C. Uninstall** the program and say exactly what is left behind and what to do with it.

## When to use it

| You want to | Do |
|---|---|
| Undo an update | Part A |
| Pause while you investigate, or because the voyage is over | Part B |
| Remove the tool from this computer for good | Part B, then Part C |

Nothing here deletes data files unless you choose to in Part C, step 6. The data files are written by the tool but are not part of
it: removing the program leaves them where they are.

## Before you start

- The version you want to go back to. If you followed [Update](update.md) you wrote it down in step 1. If not, `CHANGELOG.md`
  lists the versions, and `git tag` (in the repository folder) lists the tags.
- Which kind of install you have (`~/fud-venv/bin/pip freeze | grep free_underway`; see [Update](update.md), step 1).
- For Part A, the copy of the configuration you made before the update (`~/free_underway_data.yaml.before-update`), if the
  update involved a change of settings.

## Steps

### A. Roll back to the previous version

1. Stop the schedule first (Part B, step 1), so that no run starts half-way through.

2. Install the previous version.

   **Pip install from the repository address:**

   ```bash
   ~/fud-venv/bin/pip install "free_underway_data[all] @ git+https://github.com/botheredbybees/free_underway_data@vPREVIOUS"
   ```

   ```
   ...
       Uninstalling free_underway_data-0.0.2:
         Successfully uninstalled free_underway_data-0.0.2
   Successfully installed free_underway_data-0.0.1
   ```

   **Pip install from a folder (a git checkout):**

   ```bash
   cd ~/free_underway_data
   git checkout vPREVIOUS
   ~/fud-venv/bin/pip install ".[all]"
   ```

   ```
   HEAD is now at b40ebd5 version 0.0.1
   ...
   Successfully installed free_underway_data-0.0.1
   ```

   (`vPREVIOUS` stands for the tag you wrote down. The numbers above are those of a throwaway test copy, in which
   `v0.0.1` and `v0.0.2` were made on purpose. Installing a tag from GitHub was tested on 2026-11-29; going back to an older tag was tested against a stand-in git server.)

3. If the update changed settings, put the old configuration back:

   ```bash
   cp ~/free_underway_data.yaml ~/free_underway_data.yaml.after-update
   cp ~/free_underway_data.yaml.before-update ~/free_underway_data.yaml
   ```

4. Check.

   ```bash
   ~/fud-venv/bin/free-underway-data --version
   ~/fud-venv/bin/free-underway-data check --config ~/free_underway_data.yaml
   ```

   ```
   0.0.1
   free-underway-data check: voyage MYVOYAGE01, products sea_ice, sst_mur, chlorophyll_noaa20, argo, argo_bgc, drifters
     voyage folder /data/voyages/MYVOYAGE01: exists
     state file /home/ops/.local/state/free_underway_data/state.json: its folder is writable
     ...
   ```

5. Start the schedule again (undo Part B, step 1) and watch the next run in the log (`tail -n 3 ~/free_underway_data.log`).

   The files the newer version wrote stay as they are. The state file is read by the older version too, unless `CHANGELOG.md`
   says otherwise. If you were told the newer version wrote files in a changed format, ask before you rebuild NetCDF files with the
   older one ([Recover and rebuild](recover-and-rebuild.md)).

### B. Stop the schedule (nothing is removed)

1. Open the table and put a `#` at the start of the line:

   ```bash
   crontab -e
   ```

   ```
   #17 */3 * * * /home/ops/run_free_underway_data.sh >> /home/ops/free_underway_data.log 2>&1
   ```

2. Check that the line is now commented out:

   ```bash
   crontab -l
   ```

   A run that was already in progress finishes on its own (a run takes under a minute). To start again, take the `#` off.

   If you scheduled the tool with a systemd timer instead (see [Install](install.md), step 13b): `systemctl --user disable --now free-underway-data.timer`
   (not run here).

   While the schedule is stopped nothing is written. The satellite and model values are always the newest available, so there is no
   backlog for them: the next run writes the current value and the days in between stay empty. Argo profiles of the last 10
   days (the `days` option) are listed at the first run after the gap, late but not lost. Drifter observations look back only 12 hours,
   so a gap longer than that loses the drifter observations in it.

### C. Uninstall

1. Stop the schedule (Part B).

2. Remove the program. Two ways; the second removes more.

   | Choose | What it does |
   |---|---|
   | Remove only the package | `~/fud-venv/bin/pip uninstall -y free_underway_data`. The environment folder stays. |
   | Remove the whole environment | `rm -rf ~/fud-venv`. The folder holds only the program and its packages. |

   After `pip uninstall`:

   ```
   Successfully uninstalled free_underway_data-0.0.1
   ```

   Your data files, configuration, state file and log were still there afterwards (checked).

3. Remove the scheduler entry if it is still there. If you leave the line in the table after removing the program, every scheduled
   run writes a line like this to the log, until the line is removed:

   ```
   2026-11-29T06:56:57Z exit 127: ./run_gone.sh: line 3: /home/ops/venvGONE/bin/free-underway-data: No such file or directory
   ```

4. See what is left. This is the list:

   | What stays | Where | What it is | Delete it? |
   |---|---|---|---|
   | The data files | `<output.root>/<voyage>/satellite_and_argo_data/` | The record. CSV, `README.txt`, `netcdf/` | **No**, unless the shore team has confirmed they have a copy ([Send the outputs ashore](send-outputs-ashore.md)) and you were asked to |
   | The state file | `state_file` (default `~/.local/state/free_underway_data/state.json`) | Which Argo profiles and drifter observations were already listed, and the last result of each product | Only if you will never continue the same voyage with this tool (step 5) |
   | The cache | `cache_dir` (default `~/.cache/free_underway_data`) | Downloaded sea ice maps (deleted by the tool after 7 days) | Yes, safe: it is only downloaded again |
   | The configuration | `~/free_underway_data.yaml` | Your settings | Keep a copy somewhere safe first |
   | The account file | `accounts.env_file` (default `~/.free_underway_data.env`) | The Copernicus password and the InfluxDB token | Yes, but **after** the account or token has been closed at its provider ([Credentials](credentials.md)) |
   | The log | `~/free_underway_data.log` | Output of the scheduled runs | Keep until the voyage report is done |
   | The run script | `~/run_free_underway_data.sh` | Run by cron | Yes |

5. If you will install again later, **keep the state file**. It means the same Argo profiles and drifter observations are not listed
   a second time. If you delete it and continue the same voyage, the next run lists every Argo profile and drifter observation in
   range again as new rows in the CSV files, with the same data (shown in [Recover and rebuild](recover-and-rebuild.md)). A new
   voyage does not need the old state file: a new voyage ID makes the tool start its lists again by itself.

6. Only if you were asked to, delete what is left on purpose. Each of these is permanent:

   ```bash
   rm -rf ~/.cache/free_underway_data
   rm ~/.local/state/free_underway_data/state.json
   rm ~/run_free_underway_data.sh
   ```

   Data files: never with a wildcard. Name the one voyage folder you were asked about, and look first:

   ```bash
   ls /data/voyages/MYVOYAGE01/satellite_and_argo_data
   rm -r /data/voyages/MYVOYAGE01/satellite_and_argo_data
   ```

## How to check it worked

- Part A: `--version` prints the older number, `check` is clean, the next scheduled run shows `exit 0`.
- Part B: `crontab -l` shows the line commented out (`#` first); the log gets no new line at the next scheduled time.
- Part C: `~/fud-venv/bin/free-underway-data --version` says `No such file or directory` (or `command not found`), and `ls` of the data folder still lists
  the files you meant to keep.

## If it goes wrong

| What you see | What to do | Where to look |
|---|---|---|
| After the roll back `check` prints `configuration error:` | You are on the old version with the new configuration. Put the old configuration back (Part A, step 3). | the message |
| `pip` says `Successfully installed` but `--version` still shows the new number | You ran `pip` from another environment. Use the full path `~/fud-venv/bin/pip`. | `~/fud-venv/bin/pip freeze` |
| The log still gets lines after you stopped the schedule | There is a second entry (for example in another user's table, or a systemd timer). Find it: `crontab -l`, `sudo crontab -l -u <user>`. | `crontab -l` |
| You deleted a data folder by mistake | Stop. Do not run the tool for that voyage. Ask the shore team whether they hold a copy; the CSV files can be fetched again only for the newest days (the data sources only serve recent values), so earlier days cannot be recreated. | [Recover and rebuild](recover-and-rebuild.md) |
| The log shows `exit 127` and `No such file or directory` | The program is gone but the schedule is still there: remove the schedule (Part B) or reinstall ([Install](install.md)). | the log |
