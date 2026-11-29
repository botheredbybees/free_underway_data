# Adapters: how the tool learns the voyage and the ship's position

The tool needs two facts every time it runs: **which voyage it is** (the name of the folder it writes into) and **where the
ship is now**. Both come from small adapters that you choose in the configuration. This page lists each one and gives a full
configuration for four kinds of ship.

## What was tested

| Adapter | Status |
|---|---|
| Position `csv` | **Tested.** Run against real files (in the tests, and by hand on the machine that wrote these pages). |
| Position `fixed` | **Tested.** It is what the fake-ship walk-through uses. |
| Position `erddap` | **Experimental.** Tested against a stand-in server only (a stub that returns a recorded answer). Never run against a live ERDDAP server. |
| Position `influx` | **Experimental.** Tested against a stand-in server only. Never run against a live InfluxDB server. |
| Voyage `fixed`, `date`, `command` | **Tested.** Run by hand and in the tests. |
| Voyage `openvdm` | **Tested.** Against a stand-in that answers the way OpenVDM's `getCruiseID` service does, and, since 2026-11-29, against a real OpenVDM on a ship (the scheduled runs there use it). |

Of the four configurations below, number 3 (a CSV and a fixed voyage name, with the paths changed) and number 4 (a fixed position; this is the
fake ship) were run by hand against the real data servers. Number 1 depends on the `openvdm` voyage adapter, which has since been run against a real OpenVDM on a ship (with a CSV position, as in
that example), and number 2 on the experimental `influx` position adapter, which has only been tested against a stand-in server.

If you use an experimental adapter, run `free-underway-data check --config <file>` first. It reads the position and prints
it, so you see at once whether the adapter works on your system. The InfluxDB output (writing the results into InfluxDB, a separate
feature) is also tested against a stand-in only.

## The voyage

`voyage.source` is one of `openvdm`, `fixed`, `command`, `date`. A voyage ID may contain only letters, digits and
underscore. It becomes a folder name under `output.root`, and **the folder must already exist**. The tool never creates it. A
missing folder means "this voyage has not started": nothing is written and the run ends with exit code 0 and the message
`nothing to do yet`.

| `source` | Needs | The voyage ID is |
|---|---|---|
| `openvdm` | `url` | the `cruiseID` in the answer of an OpenVDM `getCruiseID` web service, for example `{"cruiseID": "V1_2026"}`. Any other answer is an error, not a voyage. |
| `fixed` | `id` | the text you give. Put quotes round an ID that is only digits, or YAML reads it as a number (the tool copes with that, but quotes are clearer). |
| `command` | `run` | what a shell command prints on its standard output (leading and trailing blanks removed). The command must finish in 30 seconds and exit 0. Example: `cat /data/current_voyage.txt`. |
| `date` | nothing | the UTC date of the run, `YYYYMMDD`. For a ship with no voyage names: one folder per day. |

**`command` runs the string through the shell** (Python's `subprocess.run(..., shell=True)`), as the user the job runs as, on every run, with
a limit of 30 seconds (a longer command ends the run with `nothing written: voyage command timed out after 30 s`, exit 1). So pipes,
quotes and `$(...)` in the string work, and so does anything else a shell can do. **Whoever can change the configuration file can run commands as the user the job runs as.** Keep the configuration file writable only by that
user (`chmod 644` or `600`, owned by the user; never group- or world-writable, and not in a folder others can write to), and do not use `command` with a
string that holds anything you did not write yourself.

`skip_voyages` is a list of voyage IDs that the tool ignores (for example a port period). For a skipped voyage the tool writes
nothing and exits with code 0. You can also name the voyage on the command line with `--voyage MYVOYAGE01`, which
overrides the adapter.

## The position

`position.source` is one of `csv`, `erddap`, `influx`, `fixed`. In every case the position must be recent. If the newest
position is older than `max_age_hours` (default 3) the run stops with exit code 1 and writes nothing, because a
satellite value for a place the ship left hours ago would be misleading. Whatever the source, the position must be a pair of
finite numbers with a latitude of -90 to 90 and a longitude of -360 to 360 (written 0 to 360 or -180 to 180; it is converted to
-180 to 180). Anything else is "no position" and the run stops with exit code 1.

### `csv`: the last row of a file

Reads the end of a CSV file (the last 64 KB) and takes the last row that has a valid time, latitude and longitude. The file is
rebuilt in place, so its last line may be cut off in the middle of a number (`140.12` of `140.12345`, which would put the ship in
the wrong place). The last line is therefore used only when the file ends with a line break (`\n`, `\r\n` or a lone `\r`), and every line used
must have as many cells as the header line; otherwise the line before it is used. Lines are read as CSV, so a quoted comma
(`"a,b"`) is one cell. If the header ends with empty names (a trailing comma), a row may have those trailing cells or leave them
off. An empty last value in a row is a real cell and is not trimmed. A UTF-8 byte order mark at the start of the file is ignored. Keys:

- `path`: the file. `{voyage_dir}` is replaced by `<output.root>/<voyage ID>`.
- `columns`: the names, in the header line of the file, of the `time`, `latitude` and `longitude` columns.
- `time_format`: how the time is written, as a Python `strptime` pattern. Default `%Y-%m-%d %H:%M`. The time must be **UTC**.
  An ISO time such as `2026-11-29T06:07:00Z` is `"%Y-%m-%dT%H:%M:%SZ"`.
- `max_age_hours`: default 3.

Longitudes may be written 0 to 360 or -180 to 180; the tool converts to -180 to 180. If the file does not exist yet, the run says
`nothing to do yet` and exits 0 (a new voyage). If it exists but the newest position is too old, that is exit code 1.

### `fixed`: a position you type

`latitude` (-90 to 90) and `longitude` (-360 to 360) in decimal degrees, and the time is "now". Numbers outside those limits are a
configuration error. For trying the tool out. Never use it on a moving ship.

### `erddap` (experimental): the newest row of an ERDDAP table

Keys: `url` (the ERDDAP address up to and including `/erddap`), `dataset` (a tabledap dataset), `columns` (`time`, `latitude`,
`longitude`: the variable names in the dataset), and `max_age_hours`. The tool asks the server for the row with the newest time and reads the time as ISO
8601 UTC.

### `influx` (experimental): the result of a Flux query

Keys: `url`, `org`, `query` (Flux), `token_env` (the **name** of an environment variable that holds the token; default
`INFLUX_TOKEN`) and `max_age_hours`. The tool sends the query to InfluxDB 2 and takes the last row of the answer, so the query
must return **one table**, with the columns `_time`, `latitude` and `longitude`, **oldest first**. The token is never printed
and never put in the configuration. Put the token in the file named by `accounts.env_file` (a line `INFLUX_TOKEN=...`), or in the
environment that runs the job. Use the default name `INFLUX_TOKEN`: the account file only loads variables whose names start with
`COPERNICUSMARINE_`, `EARTHDATA_` or `INFLUX_TOKEN`.

---

## Four complete configurations

Each block below is a whole working configuration. Replace the example names, addresses and paths. Check it with
`free-underway-data check --config <file>` before you rely on it. Product options are in `docs/products.md`.

### 1. A ship with OpenVDM and a merged CSV

The voyage comes from OpenVDM. The position is the last row of the merged one-minute underway file that the ship already makes
in each voyage folder. The same configuration is in `examples/ship_with_openvdm.yaml`.

```yaml
voyage:
  source: openvdm
  url: http://openvdm.example/api/warehouse/getCruiseID

position:
  source: csv
  path: "{voyage_dir}/underway/merged_1min.csv"
  columns:
    time: time_utc
    latitude: latitude_deg
    longitude: longitude_deg
  time_format: "%Y-%m-%d %H:%M"
  max_age_hours: 3

output:
  root: /data/voyages
  netcdf: true

products:
  sea_ice:
    hemisphere: antarctic
  sst_mur: {}
  chlorophyll_noaa20: {}
  argo: {}
  argo_bgc: {}
  drifters: {}
```

### 2. A ship with OpenRVDAS and an InfluxDB position

A ship whose logger (for example OpenRVDAS) writes the GPS position into an InfluxDB 2 database. The voyage name is kept in a
one-line text file. This adapter is **experimental**. The Flux query is an example: change the bucket, measurement and field
names to the ones in your database, and run it in InfluxDB's own data explorer first. It must give one table with `_time`,
`latitude` and `longitude`, oldest first.

```yaml
voyage:
  source: command
  run: "cat /data/current_voyage.txt"

position:
  source: influx
  url: http://influx.example:8086
  org: MYORG
  token_env: INFLUX_TOKEN
  max_age_hours: 3
  query: |
    from(bucket: "ship")
      |> range(start: -3h)
      |> filter(fn: (r) => r._measurement == "gps" and (r._field == "latitude" or r._field == "longitude"))
      |> pivot(rowKey: ["_time"], columnKey: ["_field"], valueColumn: "_value")
      |> keep(columns: ["_time", "latitude", "longitude"])
      |> group()
      |> sort(columns: ["_time"])

output:
  root: /data/voyages
  netcdf: true

products:
  sea_ice:
    hemisphere: both
  sst_mur: {}
  argo: {}
  drifters: {}

accounts:
  env_file: ~/.free_underway_data.env    # holds the line INFLUX_TOKEN=...
```

### 3. A ship with only a CSV and a fixed voyage name

No OpenVDM, no database. A script already writes the position to a CSV file, and you give the voyage name in the
configuration (change it by hand for each voyage, or use `command` with a text file instead).

```yaml
voyage:
  source: fixed
  id: "MYVOYAGE01"

position:
  source: csv
  path: "/data/MYVOYAGE01/gps_log.csv"
  columns:
    time: timestamp
    latitude: lat
    longitude: lon
  time_format: "%Y-%m-%dT%H:%M:%SZ"
  max_age_hours: 6

output:
  root: /data
  netcdf: false

products:
  sea_ice:
    hemisphere: antarctic
  sst_mur: {}
  chlorophyll_noaa20: {}
  argo:
    radius_km: 200
    days: 5
```

The voyage folder here is `/data/MYVOYAGE01` (`output.root` plus the voyage ID), and the position file happens to be inside it,
but it does not have to be: `path` can point anywhere.

### 4. A ship with nothing: a fixed position, for trying it out

No position file, no voyage service. The "ship" stays where you put it. This is `examples/fake_ship/config.yaml`, in short.
Use it to learn the tool, or to see what the data look like at a place you are interested in.

```yaml
voyage:
  source: fixed
  id: FAKE01

position:
  source: fixed
  latitude: -60.0
  longitude: 140.0

output:
  root: ./out
  netcdf: true

products:
  sea_ice:
    hemisphere: both
  sst_mur: {}
  chlorophyll_noaa20: {}
  argo: {}
  argo_bgc: {}
  drifters: {}

state_file: ./state.json
cache_dir: ./cache
```

## Other settings that apply to every ship

| Key | Default | Meaning |
|---|---|---|
| `output.folder` | `satellite_and_argo_data` | the folder inside the voyage folder |
| `output.netcdf` | `false` | build the NetCDF files from the CSV files after each run |
| `output.influx` | off | write the same values into InfluxDB 2 (`enabled`, `url`, `org`, `bucket` (default `satellite_context`), `token_env`) |
| `accounts.env_file` | none | a file of `NAME=value` lines for the Copernicus Marine account and the InfluxDB token. Never printed. A variable already set in the environment wins |
| `metadata` | empty | `institution`, `creator_name`, `platform`: written into the NetCDF global attributes |
| `skip_voyages` | `[]` | voyage IDs to ignore |
| `state_file` | `~/.local/state/free_underway_data/state.json` | which Argo profiles and drifter observations have been listed already. Every configuration that runs on one computer needs its own file; a run locks `<state_file>.lock` while it works |
| `cache_dir` | `~/.cache/free_underway_data` | downloaded sea ice files (deleted after 7 days). The folder may be shared with other files: only the files the tool downloaded (`asi-AMSR2-*.tif` and their `.part` temporaries) are ever deleted |

An unknown key or a wrong value is reported all at once, and the command ends with exit code 2 and writes nothing. Run
`free-underway-data check --config <file>` after every change.
