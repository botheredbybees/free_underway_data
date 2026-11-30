# Quick start

This page takes you from a plain Linux computer to a job that runs every three hours and writes satellite, model, Argo and
drifter context beside your ship's own data. Do the steps in order. After each command there is the output you should see.
If something is different, stop and read "If something goes wrong" at the end, or ask. Nobody expects you to guess.

You need:

- a Linux computer on the ship's network with internet access (a slow satellite link is fine: the first run downloads about
  1 MB, later runs about 10 to 100 KB);
- a folder that holds one folder per voyage, and a source of the ship's position (see `docs/adapters.md`);
- about half an hour. If you only want to look at what the tool does, do `examples/fake_ship` first: it needs no ship.

## 1. Check your Python

The tool needs Python 3.10 or newer. Type:

```
python3 --version
```

Expected: `Python 3.10.x` or a higher number, for example `Python 3.12.3`.

If the number is lower (for example `Python 3.8.10`), do not change the system Python. Use step 2b.

## 2. Install the tool in its own environment

An environment (a "venv") is a private folder for the tool's Python packages. It cannot break anything else on the computer.

You need a copy of this repository on the computer (a download of its folder). In the commands below, `~/free_underway_data` is
the folder you put it in. Change the path to match.

**2a. Python 3.10 or newer is already there.**

1. Make the environment:

   ```
   python3 -m venv ~/fud-venv
   ```

   (On Debian and Ubuntu this can fail with "ensurepip is not available". Then run `sudo apt install python3-venv` and
   repeat.)

2. Install the tool with everything it can use (the NetCDF writer and the Copernicus Marine tool):

   ```
   ~/fud-venv/bin/pip install "$HOME/free_underway_data[all]"
   ```

   (`$HOME` is your home folder. If you put the repository somewhere else, write that path instead. The double quotes
   keep the square brackets safe.) If the package has been published on a package index you can instead type
   `~/fud-venv/bin/pip install 'free_underway_data[all]'`.

   No Copernicus account and no NetCDF? Install the smaller set. The six products that need no account run without the large
   Copernicus package: `~/fud-venv/bin/pip install "$HOME/free_underway_data"`. Add NetCDF later with
   `~/fud-venv/bin/pip install "$HOME/free_underway_data[netcdf]"`.

**2b. The system Python is too old: use `uv`.** `uv` is a free program that downloads its own Python for the environment.

1. Install it (the one line from its own website; it installs into your home folder and needs no administrator rights):

   ```
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```

   Open a new terminal afterwards so that the `uv` command is found.

2. Make an environment with Python 3.12 and install the tool into it:

   ```
   uv venv --python 3.12 ~/fud-venv
   uv pip install --python ~/fud-venv/bin/python "$HOME/free_underway_data[all]"
   ```

**Check that it worked** (both routes):

```
~/fud-venv/bin/free-underway-data --version
```

Expected: `0.1.0` (or a later number). For the rest of this page, `free-underway-data` means `~/fud-venv/bin/free-underway-data`.
To type the short form, run `export PATH=~/fud-venv/bin:$PATH` first (it lasts until you close the terminal).

## 3. Try the fake ship

Do `examples/fake_ship/README.md` now if you have not. It takes five minutes, and afterwards every word on this page will make
sense.

## 4. Choose your adapters

Open `docs/adapters.md` and find the kind of ship that is closest to yours. You need to answer two questions:

1. How does the tool learn the voyage name? (OpenVDM, a fixed name, a text file, or the date.)
2. Where does it read the ship's position? (A CSV file, an ERDDAP server, an InfluxDB server.)

Write down the file name, the column names for time, latitude and longitude, and the time format. The time must be UTC.

## 5. Make the Copernicus Marine account (only for the four Copernicus products)

Skip this step if you do not want `currents_sea_level`, `waves`, `chlorophyll_copernicus` or `sst_ostia`. The other six products
need no account.

The account is free. It is personal: make it in your own name, with your own e-mail address, and do not share the password.
Read `docs/terms.md` first.

1. Open `https://data.marine.copernicus.eu/register` in a browser and follow the page to make an account. (The page may
   differ from this description; the site changes. This step was not done from this repository.)
2. Make a file called `.free_underway_data.env` in your home folder with two lines. Use your own user name and password:

   ```
   COPERNICUSMARINE_SERVICE_USERNAME=your_user_name
   COPERNICUSMARINE_SERVICE_PASSWORD=your_password
   ```

3. Let only you read it:

   ```
   chmod 600 ~/.free_underway_data.env
   ```

4. In the configuration (step 6) the line `env_file: ~/.free_underway_data.env` under `accounts:` points at that file. The tool reads
   the file, never prints the values, and a variable that is already set in the environment wins over the file.

**Honest note:** the Copernicus products have been run end to end only once so far: on a ship's computer on 2026-11-29, with a real
account, at a position near Tasmania, where all four worked. Far south, near ice, and in the Arctic they have not been tried. If one fails, the summary line says why, and the other products still run.

## 6. Write the configuration

Copy `examples/ship_with_openvdm.yaml` to a name you choose, for example `~/free_underway_data.yaml` (or
`/etc/free_underway_data.yaml` if more than one person uses the computer):

```
cp ~/free_underway_data/examples/ship_with_openvdm.yaml ~/free_underway_data.yaml
nano ~/free_underway_data.yaml
```

Change the lines marked `CHANGE`, and the products you want. A small configuration looks like this (the whole list of keys is in
`docs/adapters.md` and the products are in `docs/products.md`):

```yaml
voyage:
  source: fixed
  id: MYVOYAGE01

position:
  source: csv
  path: "{voyage_dir}/underway/merged_1min.csv"
  columns: {time: time_utc, latitude: latitude_deg, longitude: longitude_deg}
  time_format: "%Y-%m-%d %H:%M"
  max_age_hours: 3

output:
  root: /data/voyages
  netcdf: true

products:
  sea_ice: {hemisphere: antarctic}
  sst_mur: {}
  chlorophyll_noaa20: {}
  argo: {}
  argo_bgc: {}
  drifters: {}

accounts:
  env_file: ~/.free_underway_data.env
```

The folder `/data/voyages/MYVOYAGE01` (the `output.root` plus the voyage ID) **must exist**. The tool never makes it.

Say the sea ice hemisphere in the file, as above: with `sea_ice: {}` and no `hemisphere` the tool uses `antarctic` (a ship in the
Arctic would then get an empty concentration), and `check` prints `sea_ice: hemisphere not set, using antarctic`. Use `arctic`, or
`both` for a ship that crosses the equator.

## 7. Check the setup

```
free-underway-data check --config ~/free_underway_data.yaml
```

`check` changes nothing. It reads the configuration, finds the voyage, reads the position, and tests each server. Expected:

```
free-underway-data check: voyage MYVOYAGE01, products sea_ice, sst_mur, chlorophyll_noaa20, argo, argo_bgc, drifters
  voyage folder /data/voyages/MYVOYAGE01: exists
  state file /home/ops/.local/state/free_underway_data/state.json: its folder is writable
  position: -60.1000, 140.2000 at 2026-11-29 06:09Z
  sea_ice: ok
  sst_mur: ok
  chlorophyll_noaa20: ok
  argo: ok
  argo_bgc: ok
  drifters: ok
```

What the lines mean:

- `sea_ice: hemisphere not set, using antarctic` means `products.sea_ice` has no `hemisphere`, so the Antarctic grid is used. Set it.
- `voyage folder ...: MISSING (the job never creates it)` means the folder does not exist yet. Make it, or check the voyage name.
- `state file ...: its folder is NOT writable` means the tool could not remember which Argo profiles and drifter observations it
  has listed (for example a read-only home folder). The exit code is 1. Point `state_file` at a folder the job's user can write.
- `position: PROBLEM: newest position in ... is 5.0 h old (limit 3 h)` means the position file is stale. The exit code is 1.
  Fix the source of the position, or raise `max_age_hours` if the ship really logs rarely.
- `sst_mur: unreachable: ConnectionError` means that server cannot be reached from this computer now.
- `copernicus: account accepted` means Copernicus Marine took the username and password. `copernicus: the account was REFUSED ...` means
  it did not: fix the pair in the account file. `copernicus: could not check the account ...` means no answer: run `check` again.
- `copernicus: COPERNICUSMARINE_SERVICE_USERNAME / _PASSWORD are not set (see accounts.env_file)` means you named a Copernicus
  product but the account file was not read. Go back to step 5.

An error in the configuration file is listed all at once, and the exit code is 2, for example:

```
free-underway-data: configuration error:
- products.sea_ice.hemisphere must be one of antarctic, arctic, both, none, not 'sideways'
```

## 8. Fetch and print, writing nothing

```
free-underway-data run --config ~/free_underway_data.yaml --dry-run
```

Expected: one line per product (the product's name, then its values written as `{"column": "value", ...}`), then a summary line:

```
free-underway-data MYVOYAGE01: sea_ice ok: 1 row(s); sst_mur ok: 1 row(s); chlorophyll_noaa20 ok: 1 row(s); argo ok: 2010 row(s); argo_bgc ok: 0 row(s); drifters ok: 0 row(s); downloaded 1071 KB (not counting the Copernicus tool)
```

`ok: 0 row(s)` is normal for `argo_bgc` and `drifters`: nothing new in range. A dry run writes no files and does not change the
list of Argo profiles already seen.

## 9. Run it for real

```
free-underway-data run --config ~/free_underway_data.yaml
```

Expected: the same summary line with `netcdf ok: N file(s)` added (if `output.netcdf: true`). Then look at what was written:

```
find /data/voyages/MYVOYAGE01/satellite_and_argo_data -type f | sort
```

Expected: a `README.txt` and the CSV files (and a `netcdf` folder). Open `README.txt`: it describes every column.

## 10. Build or rebuild the NetCDF files

With `netcdf: true` they are built after every run. To build them by hand, or to rebuild after you corrected a CSV file:

```
free-underway-data netcdf --config ~/free_underway_data.yaml
```

Expected:

```
free-underway-data MYVOYAGE01: wrote 4 NetCDF file(s)
  /data/voyages/MYVOYAGE01/satellite_and_argo_data/netcdf/sea_ice_MYVOYAGE01.nc
  ...
```

The files are rebuilt from the CSV files each time, never added to. A product with no rows yet gets no file
(`no data yet, no NetCDF files written` if none has any). If the `netCDF4` package is missing, the command says so and exits 1.

## 11. Run it every three hours with cron

`cron` is the program that runs commands on a timetable. Open your table:

```
crontab -e
```

Add this one line at the end (it runs at 17 minutes past every third hour). Change the three paths to yours: type `echo $HOME` to see your
home folder, and write that in place of `/home/ops`. The command is in the environment folder you made in step 2 (`~/fud-venv/bin/free-underway-data`
if you used the names on this page). Use the full path to the
command, because cron does not know about your environment:

```
17 */3 * * * /home/ops/fud-venv/bin/free-underway-data run --config /home/ops/free_underway_data.yaml >> /home/ops/free_underway_data.log 2>&1
```

Save and leave the editor. Check the line was kept:

```
crontab -l
```

Expected: your line. A job that runs every three hours is plenty: the products change once a day or more slowly. Argo profiles and
drifter observations are listed once, the first time they are seen.

## 12. Read the log

Each run adds one line to the log. Look at the end:

```
tail -n 5 ~/free_underway_data.log
```

A good line:

```
free-underway-data MYVOYAGE01: sea_ice ok: 1 row(s); sst_mur ok: 1 row(s); chlorophyll_noaa20 ok: 1 row(s); argo ok: 0 row(s); argo_bgc ok: 0 row(s); drifters ok: 0 row(s); netcdf ok: 4 file(s); downloaded 10 KB (not counting the Copernicus tool)
```

One product that failed (the others still ran):

```
free-underway-data FAKE01: sst_mur ok: 1 row(s); waves error: copernicusmarine is not installed in this Python (3.12.3): No module named 'copernicusmarine'; downloaded 7 KB (not counting the Copernicus tool)
```

A product that failed shows `error:` and why. If every product fails (for example no internet), the exit code is 1.

A note after `ok:` in square brackets is information, for example `[new Argo platform type not in the known list: ...]` or
`[3 observation(s) dropped: position jumps away from the drifter's own track]`.

### What the exit codes mean

| Code | Meaning |
|---|---|
| 0 | The run was fine: the position was read and at least one product worked. Also 0 when there is **nothing to do yet** (see below), and when the voyage is in `skip_voyages`. |
| 1 | The run did not work: no usable position (for example one older than `max_age_hours`), the voyage could not be found, or every product failed. Nothing, or nothing new, was written. `check` also returns 1 for a position problem. |
| 2 | The configuration or the command line is wrong. Nothing was run. The message lists every problem. |

### What "nothing to do yet" means

```
free-underway-data: nothing to do yet: ./out/NOSUCH does not exist; not creating it
free-underway-data: nothing to do yet: cannot read ./data/20261129/position.csv: it does not exist yet
```

Either the voyage folder does not exist, or the position file does not exist. This is what happens before a voyage starts, so
it is not an error and the exit code is 0. Once the folder and the position file exist, the next run works. If it never stops,
check the voyage name and the `path` of the position file with `check`.

## If something goes wrong

- Run `check` first. It names the part that is wrong.
- NetCDF files are written under a temporary name and then renamed, so a reader never sees a half-written file.
- The state file is saved after the rows are written. If it cannot be saved (a read-only folder, a full disk) the run prints
  `warning: could not save the state file <path>: <reason>; the CSV files were written; the next run may list Argo profiles and
  drifters again` and **exits 1**, so cron and the health check see it. The CSV rows are already written; fix the folder, or the
  next run adds the same Argo profiles again. A `--dry-run` never saves the state and is not affected.
- A real run takes a lock on `<state_file>.lock` for its whole length, so two runs that share a state file cannot overlap. If a
  run starts while another one is using the same state file it prints `free-underway-data: another run is already using <path>;
  nothing done` and exits 0 (cron may overlap). Two configurations need two `state_file` settings, or they will share one list.
  If the filesystem cannot lock at all (some network mounts) the run prints `warning: could not lock <path>.lock (<reason>); runs
  that overlap could repeat Argo rows` once and goes ahead without a lock; keep the state file on a local disk to get the lock.
- To start a voyage's lists again (Argo and drifters seen), delete the state file named by `state_file` in your configuration (the default is `~/.local/state/free_underway_data/state.json`). The next run lists the
  profiles in range again, which adds repeated rows to the CSV files. The NetCDF builder keeps one copy of a repeated profile or
  observation.
- InfluxDB output (optional): `output.influx` in the configuration, with the token in `INFLUX_TOKEN`. `free-underway-data backfill
  --config <file>` sends the CSV files already written. Try `backfill --dry-run` first. It prints how many points would be written.
  This part is tested against a stand-in server only. If the token variable is empty or not set, `run` says `influx skipped: the token variable INFLUX_TOKEN is not set` in its summary line and `check` says `influx: the token variable INFLUX_TOKEN is not set (output.influx.token_env)`.
- A misspelled or unknown setting anywhere in the configuration file is an error, not something ignored: for example `- output.netcdff is not a known setting (known: folder, netcdf, influx, root)` (exit 2, nothing runs). Fix every line the message lists.
- If the voyage folder cannot be written by the user the job runs as, a run says `nothing written: cannot write to <folder>: Permission denied` (exit 1), `--dry-run` prints `warning: cannot write to ...`, and `check` says `voyage folder <path>: exists but is NOT writable`.
- A CSV line cut off by a power cut is left out of the NetCDF and InfluxDB output, with `warning: N malformed CSV row(s) skipped`; the next run starts its row on a new line.
- Ask. A question about a column, a flag or a message is a good question.
