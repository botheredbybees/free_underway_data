# SOP: Troubleshoot free_underway_data

Who: Data officer
Time: 5 to 30 minutes, depending on the fault

## Purpose

Find out what a message or a gap in the files means, and what to do about it. Every message quoted below is a real one that the tool
printed while this SOP was written (the places where one was not reproduced are marked). Paths and voyage names are the ones used in these SOPs.

## When to use it

Something stopped, the log shows an error, a file is missing or looks wrong, or you were asked "why is there no ... data?"

## Before you start

Do these first, in this order. They take two minutes and answer most questions:

1. Look at the last lines of the log.

   ```bash
   tail -n 5 ~/free_underway_data.log
   ```

2. Run the check. It changes nothing.

   ```bash
   ~/fud-venv/bin/free-underway-data check --config ~/free_underway_data.yaml
   ```

3. Look at the clock: `date -u`. A wrong clock explains several of the messages below.

Then find the message in the tables. `exit` is the exit code the tool returned (0 fine, 1 did not work, 2 configuration wrong).

## Steps

### 1. The run did nothing or wrote nothing

| What you see | Meaning | Fix |
|---|---|---|
| `nothing to do yet: /data/voyages/NOSUCH1 does not exist; not creating it` (exit 0) | The voyage folder does not exist. Normal before a voyage starts. | If the voyage has started: the name or `output.root` is wrong, or the folder was not made ([Voyage start and end](voyage-start-and-end.md)). `check` says `MISSING (the job never creates it)`. |
| `nothing to do yet: cannot read /data/voyages/MYVOYAGE01/underway/merged_1min.csv: it does not exist yet` (exit 0) | The folder exists but the position file does not. | Wait for the file, or correct `position.path`. |
| `nothing written: newest position in /data/voyages/MYVOYAGE01/underway/merged_1min.csv is 5.0 h old (limit 3 h)` (exit 1) | The newest position in the file is older than `max_age_hours`. `check` says `position: PROBLEM: newest position ...`. | Is the position file still being written? Is `date -u` right? After the end of a voyage this is expected. If the ship logs rarely, raise `max_age_hours`. |
| `nothing written: /data/.../merged_1min.csv: columns ('time_utc', 'latitude_deg', 'longitude_deg') not all in the header` (exit 1) | A column name in `position.columns` is not in the first line of the file. | `head -n 1 <file>` and compare letter by letter. |
| `nothing written: no valid position in the tail of /data/.../merged_1min.csv` (exit 1) | No line at the end of the file could be read as a time, a latitude and a longitude (an empty file, text where numbers should be, or a wrong `time_format`). | Look at the last lines of the file; compare with `time_format` ([Integrate with the ship's systems](integrate-with-ship-systems.md)). |
| `configuration error:` then `- --voyage '../x' is not a voyage ID (letters, digits and underscore only)` (exit 2) | A voyage ID may contain only letters, digits and underscore. The check stops names that would leave the voyage folder. | Use a plain name. |
| `nothing written: voyage command exit 3` (exit 1) | The command in `voyage.run` failed (the number is its exit code). | Run the command by hand as the same user. |
| `nothing written: OpenVDM getCruiseID answered without a cruiseID: '<html>login</html>\n'` (exit 1) | The web address answered, but not with `{"cruiseID": ...}`. | Open the address in a browser. |
| `nothing written: HTTPConnectionPool(host='...', port=...): Max retries exceeded ... Connection refused` (exit 1) | The voyage (or position) server cannot be reached. | Is the server up? Is the address right? Is it in `NO_PROXY`? |
| `this voyage is skipped (skip_voyages), nothing written` (exit 0) | The voyage is in `skip_voyages`. | Intended for port periods. Remove it from the list to run `run`, `netcdf` or `backfill` for it. |
| The log has no new lines at all | cron did not run, or the script failed before the tool started. See section 5. | |

### 2. One product, or every product, failed

The summary line shows `error:` after a product's name. The other products still run. With no internet every product fails, and the exit code is 1.

| What you see | Meaning | Fix |
|---|---|---|
| `sst_mur error: coastwatch.pfeg.noaa.gov: ProxyError: ... Max retries exceeded ...` and the products after it `error: coastwatch.pfeg.noaa.gov did not answer earlier in this run` | A host that cannot be reached is tried a few times and then **not again in the same run** (so a dead server does not hold the run up: the whole run took 8 seconds here). With no internet at all, every product says this and the exit code is 1. `check` says `unreachable: ProxyError` (or `ConnectionError`) for each. | Check the internet and the proxy ([Integrate with the ship's systems](integrate-with-ship-systems.md), step 3). It comes back by itself when the link does. |
| `sea_ice error: no Bremen AMSR2 file in the last 5 days` | The sea ice server has no map for the last five days, or could not be reached and there is no cached map. | Wait; check `check`. |
| `error: HTTP 404 from https://coastwatch.pfeg.noaa.gov/erddap/griddap/...: Error { code=404; message="Not Found: Your query produced no matching results. ...` | The server answered "no data for this request". A 404 or 400 from an ERDDAP server means no matching rows or a changed dataset. | One run is nothing. Every run for days: the source changed. Look at the project's issues ([Operate and monitor](operate-and-monitor.md), step 7); update ([Update](update.md)) when a fix is released. |
| `warning: coastwatch.pfeg.noaa.gov redirected to coastwatch.noaa.gov; the data source may have moved` at the end of the summary line | A server answered a request by sending it to another host. The run followed it and the data is fine, but the dataset has probably moved and the old address will stop working one day. | Tell the maintainer, with the line. It is shown once per pair of hosts in a run. |
| `error: erddap.ifremer.fr: HTTP 500` | The server had an internal error. A 5xx and a timeout are tried three times with waits, then reported. | Wait. It is the server's. |
| Every product `ok` but `argo ok: 0 row(s)` | Normal. Argo and drifters list only **new** profiles and observations. | See "Argo shows nothing", below. |

### 3. The Copernicus products

The four Copernicus products need the free account ([Credentials](credentials.md)). The messages below were produced here
by really running `waves` without an account, without the package, and with a wrong password. A **working** run was seen on
2026-11-29 on a ship's computer (see `docs/products.md`): it takes about 12 seconds for each of the four products, and its log has
lines starting `INFO - ... Selected dataset version` and, often, `WARNING - ... Some of your subset selection ... exceed the dataset coordinates`.
Both are normal: the second only says the newest day asked for is not published yet.

| What you see | Meaning | Fix |
|---|---|---|
| `check` ends `copernicus: the account was REFUSED ...` | Copernicus Marine does not accept the username and password in `accounts.env_file`. | [Credentials](credentials.md): fix the pair. |
| `check` ends `copernicus: COPERNICUSMARINE_SERVICE_USERNAME / _PASSWORD are not set (see accounts.env_file)`; a run says `waves error: COPERNICUSMARINE_SERVICE_USERNAME/PASSWORD are not set` | The account variables were not found. A typing mistake in `accounts.env_file` gives the same message and no other (a file that does not exist is silently ignored). | [Credentials](credentials.md): check the path and the file. |
| `waves error: copernicusmarine is not installed in this Python (3.12.3): No module named 'copernicusmarine'` | You made a minimal install. | `~/fud-venv/bin/pip install "$HOME/free_underway_data[all]"` (or `[copernicus]`), as in [Install](install.md), step 3. |
| `waves error: cmems_mod_glo_wav_anfc_0.083deg_PT3H-i: InvalidUsernameOrPassword: Learn how to recover your credentials at: https://help.marine.copernicus.eu/...` | The user name or password is wrong, or the account is not active. | Log in to the Copernicus site in a browser with the same details. Then [Credentials](credentials.md), "Change the password". |

### 4. Values that look wrong or empty

| What you see | Meaning | Fix |
|---|---|---|
| `chlor_a_mg_m3` empty, but `chlor_a_box_mean_mg_m3` has a value | Cloud, low sun or ice at the centre cell. Normal. The box mean uses the valid cells around it; `chlor_a_box_valid_fraction` says how many. | Nothing to fix. |
| `chlorophyll_noaa20 error: VIIRS chlor_a units are '...', expected mg m^-3` (or `sst_mur error: MUR analysed_sst units are ..., expected degree_C`) | The server now labels the variable with another unit. The tool stops on purpose, because a changed unit would put wrong numbers in the files. The spellings of the same unit are accepted for `chlor_a` (`mg m^-3`, `mg m-3`, `mg/m3`, `mg.m-3`, upper or lower case, with or without spaces); a different unit such as `ug/L` is refused. Tested with these spellings, not with a real server change. | Open the dataset's `info` page on the server and read the units. If it is only a respelling of the same unit, ask for a change to the accepted list (`CHL_UNITS` in `sources/coastwatch.py`). If the unit really changed, do not accept it: report it. |
| A chlorophyll or SST value empty for days | Cloud or ice, or the data server's copy is old: look at `product_age_days`. Chlorophyll can lag by weeks. | Nothing to fix; say so in the report. |
| `sea_ice_concentration_pct` empty, `ice_edge_distance_km` filled | The ship is outside the sea ice map (the map reaches about 55 S at the middle of its edges). | Normal. |
| `argo ok: 0 row(s)` for days | No new Argo profile within `radius_km` (default 300) in the last `days` (default 10) that has not been listed already. | Normal on most days. To look further, raise `radius_km` or `days` under `products: argo:`. Tell the maintainers if you think a profile near the ship was missed. |
| `argo ok: 40 row(s)` and then more the next run | At most 40 new profiles are written per run (15 for `argo_bgc`); the rest follow in the next runs. | Wait. |
| `drifters ok: 0 row(s)`, no file | No buoy within 500 km in the last 12 hours. Normal. | Nothing. |
| `[3 observation(s) dropped: position jumps away from the drifter's own track]` after `drifters ok:` | A drifter fix that would need more than 15 km/h from the buoy's own track was left out. A note, not an error. Not reproduced here. | Nothing. |
| `[new Argo platform type not in the known list: ...]` | An Argo float model the tool does not know. A note. | Tell the maintainers; the data are fine. |
| Argo `psal_qc` = 4 on every level of a profile | The float's salinity sensor is flagged bad by the Argo data centres. The values are in the file on purpose. | Use the flags ([Publish derived data](publish-derived-data.md)). |
| `warning: sst_mur_MYVOYAGE01.nc: ...: N value(s) outside [min, max]` after a `netcdf` run, or `netcdf ok: ...; warning: N variable(s) have values outside their valid range` | A value in the NetCDF file is outside the range the file itself declares for it. Values whose quality flag says "probably bad" or "bad" are not counted. The value is stored in the file unchanged, but a reader that honours the valid range (`netCDF4` does; `xarray` and pandas do not) shows it as missing: [Products](../products.md), "NetCDF files". Not reproduced here. | Look at the CSV rows for that variable. Tell the maintainers what you find. The warning does not stop anything. |

### 5. The scheduled run does not run, or runs but writes nothing

Run the same thing cron runs, in the same bare environment, and read the answer:

```bash
env -i HOME=$HOME PATH=/usr/bin:/bin /bin/sh -c "$HOME/run_free_underway_data.sh >> $HOME/free_underway_data.log 2>&1"
tail -n 2 ~/free_underway_data.log
```

| What you see | Meaning | Fix |
|---|---|---|
| `/bin/sh: 1: free-underway-data: not found` (exit 127) | The short command name is not known to cron. | Use the full path in the script and the crontab (`/home/ops/fud-venv/bin/free-underway-data`). |
| `... run_free_underway_data.sh: line 3: /home/ops/fud-venv/bin/free-underway-data: No such file or directory` and `exit 127` | The program was removed or moved. | Reinstall ([Install](install.md)) or correct the path. |
| `configuration error:` / `- cannot read the configuration file cfg/ship.yaml: No such file or directory` (exit 2) | A **relative** path to the configuration. cron runs in your home folder, not where you were. | Use a full path (`/home/ops/free_underway_data.yaml`). The same holds for every path in the configuration file: use full paths, and `~` only where this SOP shows it. |
| `Permission denied` for the script | The script is not executable. | `chmod +x ~/run_free_underway_data.sh` |
| `free-underway-data: nothing written: cannot write to /data/voyages/MYVOYAGE01/satellite_and_argo_data: Permission denied` (exit 1; no Python traceback) | The user running the job cannot write inside the voyage folder. `--dry-run` writes nothing, so it does not stop, but it prints `warning: cannot write to /data/voyages/MYVOYAGE01/satellite_and_argo_data: Permission denied (a real run would stop here)` and exits 0; `check` prints `voyage folder /data/voyages/MYVOYAGE01: exists but is NOT writable` and exits 1. | [Integrate with the ship's systems](integrate-with-ship-systems.md), step 1. |
| Nothing at all, the crontab line is there | cron may not be running, or the line has a `%` in it (cron treats `%` as a line break; write `\%`). | `systemctl status cron` (not run here; the service may be called `crond`); keep the line as in [Install](install.md). |
| The line was typed with `~/` paths | cron does not expand `~` in the command. | Full paths. |

### 6. Files that are not as expected

| What you see | Meaning | Fix |
|---|---|---|
| Argo or drifter rows appear **twice** in a day file (same data, a later `first_seen_utc`) | The state file was lost, corrupted or reset (a run for another voyage). Tested: with the state file deleted, the next run listed the same two Argo profiles again as new rows. A damaged state file does the same without a message. So does a run that was killed (power loss, `kill -9`) after the CSV rows were written and before the state file was saved: the next run lists those profiles again. Not tested with a real kill; the NetCDF files keep one copy. | [Recover and rebuild](recover-and-rebuild.md). The NetCDF files keep one copy. |
| `warning: could not save the state file /home/ops/.local/state/free_underway_data/state.json: Permission denied; the CSV files were written; the next run may list Argo profiles and drifters again` (exit 1 even though the CSV rows are written, so that cron and the health check see it) | The state file could not be saved: its folder is not writable by the user the job runs as, or the disk is full. Until it is fixed every run lists the same Argo profiles and drifter observations again, so rows repeat. `check` prints `state file <path>: its folder is NOT writable` and exits 1. | Make the folder writable, or set `state_file` to a folder the user can write, then run `check`. [Recover and rebuild](recover-and-rebuild.md) for the repeated rows. |
| `free-underway-data: another run is already using /home/ops/.local/state/free_underway_data/state.json; nothing done` (exit 0) | Another run holds the lock `<state_file>.lock`: the last run was still going, or a second job shares this state file. Nothing was written. The lock goes away when that run ends. | Normally nothing: the next run works. If it never stops, look for a stuck `free-underway-data` process. Give each configuration its own `state_file`. |
| `warning: could not lock /mnt/share/state.json.lock (No locks available); runs that overlap could repeat Argo rows` (printed once; the run goes ahead) | The filesystem that holds `state_file` cannot lock files (some network mounts without a lock daemon). The run works, but two overlapping runs would not be stopped. Tested with a stubbed `flock` that fails with `ENOLCK` and `EOPNOTSUPP`; no real mount was found that fails this way. Real mounts tried on 2026-11-29: a CIFS share (the lock works, and a second run is stopped; see the row above) and an `rclone mount` (the lock works on this computer only, which is enough for runs on one computer). | Set `state_file` to a folder on a local disk. |
| `netcdf error: ValueError: could not convert string to float: 'abc'` (exit 0) | A CSV file has a damaged value. Reproduced by putting a word where a number goes. | [Recover and rebuild](recover-and-rebuild.md), "A bad CSV day file". |
| `free_underway_data[netcdf]: the netCDF4 package is not installed; run: pip install free_underway_data[netcdf]` (exit 1) | The NetCDF writer is not installed. After a run the same appears as `netcdf error: ...needs the netCDF4 package`. | `~/fud-venv/bin/pip install "$HOME/free_underway_data[netcdf]"`. |
| `no data yet, no NetCDF files written` | No product has any CSV rows in this voyage folder. | Run once, or check the voyage name. |
| A `Traceback (most recent call last):` ending in a name such as `KeyError: 'ship_time_utc'` | A CSV file lost its first (header) line. | [Recover and rebuild](recover-and-rebuild.md). |
| A CF checker complains about a NetCDF file | The CF checker (`cfchecks`) is a developer's tool ([Development](../development.md)). The files pass it on the test data. | Send the checker's output and the file's name to the maintainers. |
| A product is missing from the NetCDF files | Its CSV files have no rows yet (a product with no rows gets no file), or it is not in `products:`. | `ls` the CSV folder. |

### 7. "I changed a setting and nothing happened", and other configuration mistakes

| What you see | Meaning | Fix |
|---|---|---|
| `configuration error:` and a list, for example `- unknown top-level key 'colour' (known: voyage, position, ...)`, `- output.netcdf must be true or false`, `- voyage.url is required`, `- products.sea_ice.hemisphere must be one of antarctic, arctic, both, none, not 'sideways'`, `- products.sst_mura is not a known product (known: ...)` (exit 2) | Every mistake is listed at once. Nothing was run. | Fix every line, then run `check` again. |
| `- cannot read the configuration file cfg/nosuch.yaml: No such file or directory` | The path after `--config` is wrong. | Use the full path. |
| `- /home/ops/free_underway_data.yaml is not valid YAML (line 5, column 1): expected ',' or ']', but got '<stream end>'` | A YAML mistake: a missing bracket, bad indentation, a tab. The line number is where the problem was noticed, often a little after the mistake. | Spaces only (no tabs), a space after every `:`. |
| `--products names ['waves'], which are not enabled in the config` (exit 2) | You asked for a product that is not under `products:` (or has `enabled: false`). | Name only enabled products. |
| `--now must look like 2026-11-27T19:45:00Z` (exit 2) | `--now` is a testing option. | Do not use it in the schedule. |
| `- output.netcdff is not a known setting (known: folder, netcdf, influx, root)` or `- products.argo.raduis_km is not a known setting (known: enabled, radius_km, days)` (exit 2) | A setting inside a block is misspelled, or does not belong where you put it. Every block is checked (`voyage`, `position`, `output`, `output.influx`, `accounts`, `metadata` and each product's options); the message names the setting with its full dotted name and lists the ones that exist there. Nothing ran. | Correct the name to one of those listed, then run `check`. |
| `- accounts.password: credentials never go in this file; put them in the file named by accounts.env_file (see docs/sops/credentials.md)` (exit 2) | A password, token or user name (`password`, `passwd`, `secret`, `token`, `username`, `user`, `api_key`, `apikey`) was written under `accounts:` in the configuration file. The tool refuses to start. | Delete the line and put the value in the account file: [Credentials](credentials.md). |
| `influx skipped: the token variable INFLUX_TOKEN is not set` at the end of the product results in the summary line (exit code unchanged); `check` prints `influx: the token variable INFLUX_TOKEN is not set (output.influx.token_env)` | InfluxDB output is on, but the token variable is empty or not set, so nothing was sent. The CSV files are written anyway. `backfill` says `the InfluxDB token variable INFLUX_TOKEN is not set` and exits 1. | [Credentials](credentials.md). |
| `influx error: http://influx.example:8086 bucket satellite_context: HTTP 401: {"code":"unauthorized",...}` (exit stays 0) | The token is wrong or may not write to that bucket. The CSV files are written anyway. | New token ([Credentials](credentials.md)); then `backfill` ([Recover and rebuild](recover-and-rebuild.md)). |
| `warning: N malformed CSV row(s) skipped` at the end of `netcdf ok: ...` in a run line, `warning: sst_mur: 1 malformed CSV row(s) skipped` from the `netcdf` command, or the same words at the end of a `backfill` line | A day file has a line with more or fewer fields than its header (usually a last line cut off by a power cut). The NetCDF and InfluxDB output leave such a line out; the NetCDF file's global attribute `comment` says `N malformed CSV row(s) were left out`. The line itself stays in the CSV file, and the next run starts its row on a new line. | [Recover and rebuild](recover-and-rebuild.md), Case 4. |

## What to attach to a bug report

Gather these, in this order, and send them together. None of them contains a password (the configuration has none by design; check
yours before you send it).

1. What you did and what you expected, in two sentences, and the UTC time it happened.
2. The version and how it was installed:

   ```bash
   ~/fud-venv/bin/free-underway-data --version
   ~/fud-venv/bin/pip freeze | grep free_underway
   python3 --version
   ```

3. The configuration file `~/free_underway_data.yaml` (look at it first; remove addresses you do not want to share).
4. The last 20 lines of the log:

   ```bash
   tail -n 20 ~/free_underway_data.log
   ```

5. The output of `check` and of `run --dry-run | tail -n 1`.
6. The status block ([Operate and monitor](operate-and-monitor.md)).
7. For a problem with one product: the first line (header) and last two lines of its newest CSV file.
8. The output of `date -u`.

## How to check it worked

- [ ] `check` ends clean, and the next scheduled run shows `exit 0` with no `error` after any product.
- [ ] A file that was missing now exists (`ls`), or you know why it is missing (the tables above).
- [ ] You wrote down what you changed.

## If it goes wrong

| What you see | What to do | Where to look |
|---|---|---|
| The message is not in these tables | Gather the list under "What to attach to a bug report" and ask. A message the tool prints always starts `free-underway-data` or names a product; anything else (a Python `Traceback`) means a fault in the tool or its files. | the log |
| You are not sure whether data was lost | It was not lost by the tool: the CSV files only grow. See [Recover and rebuild](recover-and-rebuild.md). | the voyage folder |
| It worked, then stopped after an update | [Roll back and uninstall](rollback-and-uninstall.md), Part A. | `--version`, the log |
