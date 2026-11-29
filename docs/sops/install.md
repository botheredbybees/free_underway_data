# SOP: Install free_underway_data and start the schedule

Who: Data officer (you type commands in a terminal; you need no Python knowledge)
Time: About 45 minutes the first time, of which 10 to 15 minutes is waiting for downloads

## Purpose

At the end of this SOP the tool is installed in its own private folder, has a configuration that fits your ship, has made its first
files, and runs by itself every three hours.

## When to use it

- A new ship, or a new computer on the ship, where the tool has never been installed.
- A computer where the tool was removed (see [Roll back and uninstall](rollback-and-uninstall.md)) and is to be installed again.

Not for moving an installed tool to a newer version: use [Update](update.md).

## Before you start

You need:

| What | Notes |
|---|---|
| A Linux computer on the ship's network | Tried on an Ubuntu-family system. The tool never changes anything outside its own folders, its output folder, its state file and its cache. |
| Internet access from that computer | A slow satellite link is fine. See [Integrate with the ship's systems](integrate-with-ship-systems.md) for the proxy setting and for how much is downloaded. |
| Python 3.10 or newer, or the program `uv` | Step 1 tells you which. Tried on 3.10, 3.11, 3.12 and 3.13; the ship's own copy runs on 3.12. Newer than 3.13 has not been tried (list: [Development](../development.md), "Python and dependency versions"). |
| About 600 MB of free disk for the program | Measured: 550 MB with everything installed, 150 MB for the minimal install. The data files are extra (about 1 to 3 MB a day). |
| `cron` (the usual scheduler) | Or systemd timers: step 12 shows both. |
| A copy of the tool | Either a folder (`~/free_underway_data`) or the address of the GitHub repository. See the table below. |
| The voyage folder and a source of the ship's position | The folder must already exist. Which source is described in [Integrate with the ship's systems](integrate-with-ship-systems.md). |
| Optional: a free Copernicus Marine account | Only for the four Copernicus products. The other six need no account. Do the account later if you are short of time. |

Choose what to install:

| Choose | When | What you type in step 3 |
|---|---|---|
| Everything (`[all]`) | You want NetCDF files and might want the Copernicus products | `...[all]` |
| Minimal (no brackets) | No NetCDF, no account, smallest and quickest | no `[all]` |

You can add the NetCDF writer to a minimal install later with the same command and `[netcdf]`.

Choose where the tool comes from:

| Choose | When | Status |
|---|---|---|
| A copy of the repository in `~/free_underway_data` | You were given the folder (a download or a copy on a USB stick) | Works. Used in all the steps below. |
| `git+https://github.com/botheredbybees/free_underway_data@vX.Y.Z` | The repository is public (or you have access to it) and the tag `vX.Y.Z` exists | Tested against GitHub on 2026-11-29 with no GitHub login: `[all]` installed from `main` and from the tag `v0.1.0`. Upgrade and downgrade between tags were tested against a stand-in git server on the same computer. |
| `pip install free_underway_data[all]` from a package index | Never, until the tool is published on one | Not available yet. |

## Steps

1. Look at the Python version.

   ```bash
   python3 --version
   ```

   ```
   Python 3.12.3
   ```

   - `3.10` or a higher number: go to step 2a.
   - A lower number (for example `3.8.10`): do **not** change the system Python. Use step 2b.

2. Make the private environment (an empty folder that will hold the tool and its packages; it cannot break anything else).

   **2a. Python 3.10 or newer is there.**

   ```bash
   python3 -m venv ~/fud-venv
   ```

   Expected: no output. If it says `ensurepip is not available`, run `sudo apt install python3-venv` and repeat.

   **2b. The system Python is too old: use `uv`.** `uv` downloads its own Python and needs no administrator rights.

   ```bash
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```

   Open a new terminal (so that the `uv` command is found), then:

   ```bash
   uv venv --python 3.12 ~/fud-venv
   ```

   ```
   Using CPython 3.12.3 interpreter at: /usr/bin/python3.12
   Creating virtual environment at: /home/ops/fud-venv
   ```

   (The one-line `uv` installer was not run here, because `uv` was already installed. `uv venv` and `uv pip install` were run.)

3. Install the tool into it. Use the line that matches your choices. The quotes matter.

   **3a. From a copy of the repository, with `pip` (environment made in 2a):**

   ```bash
   ~/fud-venv/bin/pip install "$HOME/free_underway_data[all]"
   ```

   **3b. From a copy of the repository, with `uv` (environment made in 2b):**

   ```bash
   uv pip install --python ~/fud-venv/bin/python "$HOME/free_underway_data[all]"
   ```

   **3c. From GitHub, a named version:**

   ```bash
   ~/fud-venv/bin/pip install "free_underway_data[all] @ git+https://github.com/botheredbybees/free_underway_data@vX.Y.Z"
   ```

   For the minimal install take `[all]` out of the line. Installing the full set took 67 seconds on a fast connection here;
   on a ship link allow 10 to 15 minutes. The last line of the output is:

   ```
   Successfully installed Pillow-13.0.0 PyYAML-6.0.4 ... free_underway_data-0.1.0 ... numpy-2.5.5 ...
   ```

   **If you get `ERROR: Package 'free-underway-data' requires a different Python: 3.9.25 not in '>=3.10'`**, your Python is
   too old: go back to step 2b.

4. Check the command exists. From now on the full path is used, so you do not have to "switch the environment on".

   ```bash
   ~/fud-venv/bin/free-underway-data --version
   ```

   ```
   0.1.0
   ```

   (The number is the version you installed.)

5. Optional: the Copernicus Marine account. Skip this step if you only want the six products that need no account.
   Follow [Credentials](credentials.md), "Create the Copernicus account". **Not tested here** (no account was made).

6. Write the configuration. Copy the example that is closest to your ship and open it:

   ```bash
   cp ~/free_underway_data/examples/ship_with_openvdm.yaml ~/free_underway_data.yaml
   nano ~/free_underway_data.yaml
   ```

   Change the lines marked `CHANGE`. If you are not sure where the voyage name and the position come from on your ship, do
   [Integrate with the ship's systems](integrate-with-ship-systems.md) now: it has a worked example for four kinds of ship.
   Choose the products by keeping or removing lines under `products:`. Save in `nano` with Ctrl+O, Enter, then leave with Ctrl+X.

7. Make sure the voyage folder exists. The tool never makes it.

   ```bash
   ls -d /data/voyages/MYVOYAGE01
   ```

   ```
   /data/voyages/MYVOYAGE01
   ```

   If it says `No such file or directory`, either the voyage name or `output.root` is wrong, or the voyage has not started.

8. Check the setup. Nothing is written.

   ```bash
   ~/fud-venv/bin/free-underway-data check --config ~/free_underway_data.yaml
   ```

   ```
   free-underway-data check: voyage MYVOYAGE01, products sea_ice, sst_mur, chlorophyll_noaa20, argo, argo_bgc, drifters
     voyage folder /data/voyages/MYVOYAGE01: exists
     state file /home/ops/.local/state/free_underway_data/state.json: its folder is writable
     position: -60.1000, 140.2000 at 2026-11-29 06:41Z
     sea_ice: ok
     sst_mur: ok
     chlorophyll_noaa20: ok
     argo: ok
     argo_bgc: ok
     drifters: ok
   ```

   Every line must be `ok` or `exists`. Anything else: see "If it goes wrong" below. An error in the configuration is listed all at
   once and the exit code is 2 (see [Troubleshoot](troubleshoot.md)).

9. Fetch and print, writing nothing. The command prints many lines; `tail -n 1` keeps only the summary.

   ```bash
   ~/fud-venv/bin/free-underway-data run --config ~/free_underway_data.yaml --dry-run | tail -n 1
   ```

   ```
   free-underway-data MYVOYAGE01: sea_ice ok: 1 row(s); sst_mur ok: 1 row(s); chlorophyll_noaa20 ok: 1 row(s); argo ok: 2010 row(s); argo_bgc ok: 0 row(s); drifters ok: 0 row(s); downloaded 1070 KB (not counting the Copernicus tool)
   ```

   `argo_bgc ok: 0 row(s)` and `drifters ok: 0 row(s)` are normal: nothing new in range. The first run downloads about 1 MB
   (most of it is the sea ice map).

10. The first real run. This writes the files.

    ```bash
    ~/fud-venv/bin/free-underway-data run --config ~/free_underway_data.yaml
    ```

    ```
    free-underway-data MYVOYAGE01: sea_ice ok: 1 row(s); sst_mur ok: 1 row(s); chlorophyll_noaa20 ok: 1 row(s); argo ok: 2010 row(s); argo_bgc ok: 0 row(s); drifters ok: 0 row(s); netcdf ok: 4 file(s); downloaded 120 KB (not counting the Copernicus tool)
    ```

    (`netcdf ok: 4 file(s)` appears only if `output.netcdf: true` and the NetCDF writer is installed.)

11. Look at what was written.

    ```bash
    find /data/voyages/MYVOYAGE01/satellite_and_argo_data -type f | sort
    ```

    ```
    /data/voyages/MYVOYAGE01/satellite_and_argo_data/README.txt
    /data/voyages/MYVOYAGE01/satellite_and_argo_data/argo/argo_profile_levels_nearby_2026-11-29.csv
    /data/voyages/MYVOYAGE01/satellite_and_argo_data/argo/argo_profiles_nearby_2026-11-29.csv
    /data/voyages/MYVOYAGE01/satellite_and_argo_data/bremen_amsr2/sea_ice/sea_ice_2026-11-29.csv
    /data/voyages/MYVOYAGE01/satellite_and_argo_data/netcdf/argo_MYVOYAGE01.nc
    /data/voyages/MYVOYAGE01/satellite_and_argo_data/netcdf/chlorophyll_noaa20_MYVOYAGE01.nc
    /data/voyages/MYVOYAGE01/satellite_and_argo_data/netcdf/sea_ice_MYVOYAGE01.nc
    /data/voyages/MYVOYAGE01/satellite_and_argo_data/netcdf/sst_mur_MYVOYAGE01.nc
    /data/voyages/MYVOYAGE01/satellite_and_argo_data/noaa_coastwatch/chlorophyll_noaa20/chlorophyll_noaa20_2026-11-29.csv
    /data/voyages/MYVOYAGE01/satellite_and_argo_data/noaa_coastwatch/sst_mur/sst_mur_2026-11-29.csv
    ```

    The file names carry the UTC date. Open `README.txt` (it describes every column) with `less`; leave `less` with `q`.

12. Make the small script that cron will run. It adds the UTC time and the exit code in front of each log line, which the tool
    does not do by itself. Open a new file:

    ```bash
    nano ~/run_free_underway_data.sh
    ```

    Type these lines (change `/home/ops` to your home folder: cron does not know `~`):

    ```
    #!/bin/bash
    # Run free_underway_data once and put the UTC time and the exit code in front of its output.
    out=$(/home/ops/fud-venv/bin/free-underway-data run --config /home/ops/free_underway_data.yaml 2>&1)
    rc=$?
    echo "$(date -u +%FT%TZ) exit $rc: $out"
    exit $rc
    ```

    Save (Ctrl+O, Enter, Ctrl+X), then make it runnable and try it once the way cron would run it (with an almost empty environment):

    ```bash
    chmod +x ~/run_free_underway_data.sh
    env -i HOME=$HOME PATH=/usr/bin:/bin /bin/sh -c "$HOME/run_free_underway_data.sh >> $HOME/free_underway_data.log 2>&1"
    tail -n 1 ~/free_underway_data.log
    ```

    ```
    2026-11-29T06:55:17Z exit 0: free-underway-data MYVOYAGE01: sea_ice ok: 1 row(s); sst_mur ok: 1 row(s); chlorophyll_noaa20 ok: 1 row(s); argo ok: 0 row(s); argo_bgc ok: 0 row(s); drifters ok: 0 row(s); netcdf ok: 4 file(s); downloaded 10 KB (not counting the Copernicus tool)
    ```

13. Start the schedule.

    | Choose | When |
    |---|---|
    | cron (below) | The normal case |
    | A systemd timer | Your computer does not use cron, or your IT rules say so. The two small files are in step 13b. |

    **13a. cron.** Open your table of scheduled jobs:

    ```bash
    crontab -e
    ```

    Add this one line at the end (17 minutes past every third hour; use full paths):

    ```
    17 */3 * * * /home/ops/run_free_underway_data.sh >> /home/ops/free_underway_data.log 2>&1
    ```

    Save and leave the editor, then look at what was saved:

    ```bash
    crontab -l
    ```

    ```
    17 */3 * * * /home/ops/run_free_underway_data.sh >> /home/ops/free_underway_data.log 2>&1
    ```

    The five fields are minute, hour, day of month, month, day of week. The line was checked field by field for valid ranges;
    it was not installed into a real crontab here. `cron` uses the computer's own time zone for the hour, which does not matter
    for "every third hour". Everything the tool writes is in UTC whatever the time zone is.

    **13b. systemd timer instead** (not run as a timer here; the two files passed `systemd-analyze verify --user` and
    `systemd-analyze calendar` with no complaint). Put `free-underway-data.service` and `free-underway-data.timer` in
    `~/.config/systemd/user/`:

    ```
    [Unit]
    Description=free_underway_data run

    [Service]
    Type=oneshot
    ExecStart=/home/ops/run_free_underway_data.sh
    ```

    ```
    [Unit]
    Description=free_underway_data every three hours

    [Timer]
    OnCalendar=*-*-* 00/3:17:00
    Persistent=true

    [Install]
    WantedBy=timers.target
    ```

    Then `systemctl --user daemon-reload` and `systemctl --user enable --now free-underway-data.timer`. A systemd service does
    not write the log file by itself; read the output with `journalctl --user -u free-underway-data.service`.

14. Wait for the next scheduled time (up to three hours). Then look at the end of the log:

    ```bash
    tail -n 3 ~/free_underway_data.log
    ```

    You should see a new line with a new time and `exit 0`. If nothing new appears, see "If it goes wrong".

## How to check it worked

- [ ] `free-underway-data --version` prints a version number.
- [ ] `check` shows `exists` for the voyage folder, a position, and `ok` for every product.
- [ ] A real run made the `README.txt` and one CSV file per working product (Argo and drifter files may be missing: nothing in range).
- [ ] The log has a line with `exit 0` that was written by cron, not by you.
- [ ] `crontab -l` shows your line.

## If it goes wrong

| What you see | What to do | Where to look |
|---|---|---|
| `python3: command not found` | The computer has no Python 3. Ask for it to be installed, or use step 2b. | |
| `ERROR: Package ... requires a different Python` | Python is older than 3.10. Use step 2b. | |
| `ERROR: Could not find a version that satisfies the requirement ... (from versions: none)`, often after `Cannot connect to proxy` or `Temporary failure in name resolution` | No internet from this computer. Check the proxy ([Integrate with the ship's systems](integrate-with-ship-systems.md)), then repeat step 3. | the lines above the error |
| `command not found` when you type `free-underway-data` | You typed the short name. Use the full path `~/fud-venv/bin/free-underway-data`. | |
| `check` says `MISSING (the job never creates it)` | The voyage folder does not exist. Make it only if the voyage really has started; otherwise wait. | `check` |
| `check` says `position: PROBLEM: ...` | The position source is wrong or old. See [Troubleshoot](troubleshoot.md). | `check` |
| `check` says `unreachable: ...` for a product | That server cannot be reached from this computer. Try again later; look at the proxy setting. | `check` |
| `configuration error:` and a list | Fix every line of the list, then repeat step 8. Exit code 2 means nothing was run. | the message itself |
| The log has no new line after the scheduled time | cron did not run the script. Check `crontab -l`, then run step 12's `env -i ...` test again. The most common mistakes are `~` instead of a full path, and a script that is not `chmod +x`. | the log, `crontab -l` |
| The log has a line with `exit 1` or `exit 2` | Read the text after it and go to [Troubleshoot](troubleshoot.md). | the log |

When in doubt, stop and ask. A question about a message is a good question.
