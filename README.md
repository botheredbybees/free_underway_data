# free_underway_data

Satellite, model, Argo and drifter context at a ship's position, written as CSV and NetCDF files beside the ship's own underway
data. For a data officer on any research vessel. It uses free public data, and for six of the ten products it needs no account.

**What it is.** Every few hours it reads the ship's position, asks free public servers for the satellite, model, Argo float and
drifter values at that place, and appends them to daily CSV files in the voyage's own folder. It can also build CF-compliant NetCDF
files from those CSV files. Each row says what time the product is valid for, how old it was, and where it came from.

**What it is not.** The values are **not ship measurements**. A satellite value is a daily or coarser field from a day or more ago. An Argo
profile is one float's profile, taken somewhere else. The tool **never changes your merged underway product**: it writes
sidecar files, and you decide whether and how to join them (`docs/merge-cookbook.md`). An empty field means no value (cloud, ice, no pass).
Nothing is interpolated or filled in.

## The ten products

| Name | What | Needs an account |
|---|---|---|
| `sea_ice` | Sea ice concentration and distance to the ice edge (University of Bremen AMSR2) | No |
| `sst_mur` | Sea surface temperature (MUR, via NOAA CoastWatch) | No |
| `chlorophyll_noaa20` | Chlorophyll-a, VIIRS NOAA-20 (via NOAA CoastWatch) | No |
| `argo` | Argo float profiles near the ship | No |
| `argo_bgc` | Argo biogeochemical float profiles near the ship | No |
| `drifters` | Surface drifting buoys near the ship (NOAA OSMC) | No |
| `currents_sea_level` | Sea level and geostrophic currents (Copernicus Marine) | Yes, free |
| `waves` | Wave height and direction, wave model (Copernicus Marine) | Yes, free |
| `chlorophyll_copernicus` | Multi-sensor chlorophyll-a (Copernicus Marine) | Yes, free |
| `sst_ostia` | Sea surface temperature, OSTIA (Copernicus Marine) | Yes, free |

The four Copernicus products need a free Copernicus Marine account. They have been run end to end on a ship's computer with a real
account (details in `docs/products.md`), but not yet far south or in the Arctic. Details of every product, its columns and its flags: `docs/products.md`.

## Install

You need Python 3.10 or newer (if your system Python is older, `docs/quickstart.md` shows the `uv` route; the versions that have been tried are listed in `docs/development.md`, "Python and dependency versions"). Go into a copy of
this repository (the folder that holds `pyproject.toml`; the commands below assume it is `~/free_underway_data`) and install
into a virtual environment:

```
cd ~/free_underway_data
python3 -m venv ~/fud-venv
~/fud-venv/bin/pip install ".[all]"
```

`[all]` adds the NetCDF writer and the Copernicus Marine tool. If the package has been published on a package index,
`pip install free_underway_data[all]` does the same. The minimal install, without an account and without NetCDF, is
`pip install .`: the six products that need no account run with it.

## Try it in five minutes, with no ship

`examples/fake_ship` is a ship that sits at 60 S, 140 E. It needs only an internet connection. The first command makes the
`free-underway-data` command known in this terminal (the install above put it inside `~/fud-venv`, which is not on your path
until you do this); repeat it in every new terminal.

```
source ~/fud-venv/bin/activate
cd ~/free_underway_data
cp -r examples/fake_ship ~/fake_ship
cd ~/fake_ship
mkdir -p out/FAKE01
free-underway-data check --config config.yaml
free-underway-data run --config config.yaml --dry-run
free-underway-data run --config config.yaml
free-underway-data netcdf --config config.yaml
```

`examples/fake_ship/README.md` explains each step and shows what you should see.

## A configuration

One YAML file describes the ship. This one is for a ship that has a merged one-minute CSV in each voyage folder (more kinds of ship
are in `docs/adapters.md`):

```yaml
voyage:
  source: fixed                     # openvdm, fixed, command or date
  id: MYVOYAGE01

position:
  source: csv                       # csv, erddap, influx or fixed
  path: "{voyage_dir}/underway/merged_1min.csv"
  columns: {time: time_utc, latitude: latitude_deg, longitude: longitude_deg}
  time_format: "%Y-%m-%d %H:%M"     # UTC
  max_age_hours: 3

output:
  root: /data/voyages               # the folder /data/voyages/MYVOYAGE01 must already exist
  netcdf: true

products:
  sea_ice: {hemisphere: antarctic}  # antarctic, arctic, both or none
  sst_mur: {}
  chlorophyll_noaa20: {}
  argo: {radius_km: 300, days: 10}
  argo_bgc: {}
  drifters: {}
```

The commands are `check` (looks, writes nothing), `run` (`--dry-run` prints without writing), `netcdf` (rebuilds the NetCDF files from
the CSV files) `backfill` (sends the CSV files to InfluxDB, not to be confused with the next) and `history` (makes the files for a voyage that is already over, from a track file of its positions: `docs/sops/history-past-voyages.md`). Exit code 0 means fine (or nothing to do yet), 1 means the run did
not work, and 2 means the configuration is wrong.

## Run it every three hours

```
17 */3 * * * free-underway-data run --config /etc/free_underway_data.yaml >> ~/free_underway_data.log 2>&1
```

Use the full path to the command (for example `/home/ops/fud-venv/bin/free-underway-data`), because cron does not know your
environment. `docs/quickstart.md` goes through it step by step, including how to read the log.

## The documents

- `docs/quickstart.md`: install, the Copernicus account, configuration, `check`, `run`, cron, the log and the exit codes.
- `docs/adapters.md`: how the voyage and the position are found, with a full configuration for four kinds of ship.
  Which adapters are tested and which are experimental.
- `docs/products.md`: each of the ten products: source, lag, options, files, columns and units, the Argo quality flags, NetCDF names.
- `docs/matching-study.md`: how closely each context product matched ship measurements on 30 voyages, and the settings recommended from that.
- `docs/merge-cookbook.md`: joining the context to your own underway product (pandas and xarray).
- `docs/terms.md`: the terms of each data source and the attribution lines. **Read before you publish anything.**
- `docs/sops/README.md`: the standard operating procedures for a ship's data officer: install, update, roll back, connect to the
  ship's systems, send the files ashore, operate and monitor, start and end a voyage, troubleshoot, credentials, recover and
  rebuild, and what to check before publishing. It also holds the three procedures for maintainers: add a data source, add an
  output, make a release.
- `docs/development.md`: setting up to work on the code, running the tests, and checking a NetCDF file against the CF conventions.
- [CONTRIBUTING.md](CONTRIBUTING.md): how to set up, test and propose a change (including a new source). [CHANGELOG.md](CHANGELOG.md): what changed in each version, and what is not yet tested.
- `examples/`: `fake_ship` (no ship needed) and `ship_with_openvdm.yaml`.

## Licence

MIT, see `LICENSE`. That covers the code. The tool and its documents hold no data and redistribute none: the data belong to their
providers, and each provider's terms apply (`docs/terms.md`). The one exception is the test suite: `tests/golden/responses/` holds a few small
recorded answers from public servers (NOAA CoastWatch ERDDAP, the Ifremer ERDDAP for Argo, and NOAA OSMC), about 250 KB in all, replayed by the
tests and used for nothing else; they are not in the installed package. Their sources and terms are in `docs/terms.md` and `tests/golden/README.txt`.
