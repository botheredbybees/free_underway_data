# SOP: Connect free_underway_data to the ship's own systems

Who: Data officer
Time: 1 to 2 hours the first time (less if your ship matches one of the four worked examples)

## Purpose

Tell the tool where the voyage name and the ship's position come from on your ship, set the file permissions and the network settings
it needs, and, if you want, get the finished files into a server the ship already runs (ERDDAP, a dashboard in InfluxDB and Grafana)
or next to the ship's merged underway product.

## When to use it

- Before the first [install](install.md) is finished: step 6 of the install needs the answers from here.
- When the ship changes how it records the voyage or the position (a new logging system, a new file name).
- When someone asks for the files to appear in a ship's data server or dashboard.

## Before you start

You need to find out four facts. Write them on paper first.

1. How does the ship name the **current voyage**, and where can a program read that name?
2. Where can a program read the ship's **latest position** (a file, a server), and what are the names of its time, latitude and
   longitude columns, and how is the time written? **The time must be UTC.**
3. Where does the folder of one voyage live? The tool writes into `<output.root>/<voyage ID>/` and **never creates that folder**.
4. Which computer will run the tool, and which user account runs its scheduled jobs?

Choose the voyage source:

| Your ship has | Choose `voyage.source` | Also write | Status |
|---|---|---|---|
| OpenVDM (or anything that answers a web address with `{"cruiseID": "<ID>"}`) | `openvdm` | `url:` the web address | Tested against a stand-in that answers that way (below), and against a real OpenVDM on a ship on 2026-11-29 (the scheduled runs there use it). |
| A file or a command that prints the current voyage name | `command` | `run: "cat /data/current_voyage.txt"` | Tested. The command has 30 seconds and must exit 0. |
| Nothing: one name for the whole voyage, changed by hand | `fixed` | `id: "MYVOYAGE01"` | Tested. You must edit it at every voyage ([Voyage start and end](voyage-start-and-end.md)). |
| Nothing, and one folder per day is fine | `date` | nothing | Tested. The ID is the UTC date, `20261129`. |

Choose the position source:

| Your ship has | Choose `position.source` | Status |
|---|---|---|
| A merged one-minute CSV in each voyage folder | `csv` | Tested on real files. |
| An ERDDAP server holding the underway data | `erddap` | Experimental: tested only against a stand-in answer. |
| InfluxDB 2 holding the position (for example filled by OpenRVDAS) | `influx` | Experimental: tested only against a stand-in server (below). |
| Nothing (trying the tool, or a ship that stays put) | `fixed` | Tested. Never use it on a moving ship. |

All the keys, with a full configuration for four kinds of ship, are in [the adapters page](../adapters.md). This SOP does not repeat them.

## Steps

1. **Permissions.** The scheduled job runs as one user. That user must be able to:

   - read the position file (or reach the position server),
   - **write inside the voyage folder** (the tool makes `satellite_and_argo_data/` in it),
   - read and write the state file and the cache folder (by default in that user's home folder).

   Test the write permission with a real file. `check` and `--dry-run` now say so too (tested: with a voyage folder that could not be
   written, `check` printed `voyage folder ...: exists but is NOT writable`, `--dry-run` printed `warning: cannot write to ...` and
   still exited 0, and a real run printed `nothing written: cannot write to ...: Permission denied` and exited 1, with no Python error):

   ```bash
   touch /data/voyages/MYVOYAGE01/.write_test && rm /data/voyages/MYVOYAGE01/.write_test && echo "writable"
   ```

   ```
   writable
   ```

   If it says `Permission denied`, fix the folder's owner or group. The files the tool writes get the permissions of the user's own
   default (typically group-writable, `rw-rw-r--`); other ship staff can read them if the folder allows.

   **The configuration file needs a permission too, and it is a security one.** If you use `voyage.source: command`, the string in the file is run
   through the shell (`shell=True`) as the job's user at every run, with a 30-second limit ([Adapters](../adapters.md)). So anyone who can write
   to the configuration file can run commands as that user. Make the file writable only by the user who runs the job (`chmod go-w
   ~/free_underway_data.yaml`; check with `ls -l`, which must not show a `w` in the group or other columns), and keep it in a folder that only that
   user can write to.

   The tool did not make the voyage folder, and does not do so: someone has to. On many ships the data management system makes it
   when the voyage starts; on others the data officer does by hand ([Voyage start and end](voyage-start-and-end.md)).

2. **Which computer.** There is no wrong answer, only a trade-off:

   | Choose | Good | Take care |
   |---|---|---|
   | The same computer that makes the merged underway file | The position file is local; nothing to share | A busy computer: the tool is small (a run took 10 to 20 seconds here), but give it its own user if you can |
   | A separate computer | Nothing else is disturbed | The position must be reachable over the network (`erddap`, `influx`, or a shared folder); the voyage folder must be mounted there, and writable |

   Run the tool from **one** computer for a voyage. Two computers writing the same voyage folder would each add their own rows, so every row would be there twice.
   Two scheduled runs on one computer cannot overlap: a real run takes a lock on `<state_file>.lock`, and a run that starts while
   another is using the same state file prints `another run is already using <state file>; nothing done` and exits 0. Give two
   configurations (for example two jobs with different products) two different `state_file` settings, or they share one list of
   profiles already seen. `flock -n` in front of the command in `~/run_free_underway_data.sh` still works and is not needed. The lock was tested on a local disk and
   on a real CIFS (Windows) file share on a ship computer: the second run was stopped on both (version 0.1.1 or newer; 0.1.0 did not stop it on CIFS).

3. **Proxy and internet.** The tool reaches several public servers (see `docs/products.md`). If the ship's internet goes through
   a proxy, set it for the job. In `~/run_free_underway_data.sh`, above the `out=` line, add the two lines your IT staff gave you:

   ```
   export HTTPS_PROXY=http://proxy.example:3128
   export HTTP_PROXY=http://proxy.example:3128
   ```

   Servers on the ship's own network (OpenVDM, InfluxDB, an ERDDAP on the ship) must **not** go through the proxy: list them in
   `NO_PROXY`:

   ```
   export NO_PROXY=openvdm.example,influx.example,ship-pc
   ```

   Tested: with the proxy set to a closed port, every external product failed with `ProxyError`, and a voyage lookup to a ship-network
   address named in `NO_PROXY` still worked. A working proxy was not available to test with. The same variables are read by the Copernicus Marine tool.

4. **How much is downloaded** (measured on a real ship-position at 60 S; the summary line of each run ends `downloaded N KB`):

   | Run | Downloaded |
   |---|---|
   | The first run, or the first run of a new day (one sea ice map for each hemisphere in use) | about 950 KB to 1.1 MB |
   | An ordinary run | about 10 KB |
   | A run that lists new Argo profiles | about 100 KB more (measured: 120 KB for two profiles) |
   | A day | about 1 MB plus 8 runs of 10 KB |

   The number does not count the Copernicus tool (it prints no size). If the link is very slow, run less often: every 6 hours
   (`17 */6 * * *`) loses nothing, because the products change once a day or more slowly. Drifter observations look back only 12
   hours, so do not go slower than every 12 hours with drifters switched on.

5. **Time zone and clock.** Everything the tool writes is UTC (file names too). The ship computer's clock must be right: the tool
   compares the position's time with the computer's clock, and a clock that is wrong by more than `max_age_hours` makes every run
   stop with `newest position ... is N h old`. Check with `date -u`.

6. **Choose the worked example that is closest to your ship** (below), write the configuration, and run `check` until every line is
   clean. Then continue with [Install](install.md), step 9.

7. **Optional: get the files into the ship's services.** See "ERDDAP", "InfluxDB and Grafana" and "Joining to the ship's own product" below.

## The four worked examples

Each one shows the lines that differ between ships (the complete configurations are in [the adapters page](../adapters.md)) and the
output of `check` that tells you it works. The outputs were produced by really running `check`; paths and the voyage name were
changed to the ones used in these SOPs.

### 1. A ship with OpenVDM and a merged CSV

```yaml
voyage:
  source: openvdm
  url: http://openvdm.example/api/warehouse/getCruiseID

position:
  source: csv
  path: "{voyage_dir}/underway/merged_1min.csv"
  columns: {time: time_utc, latitude: latitude_deg, longitude: longitude_deg}
  time_format: "%Y-%m-%d %H:%M"
```

```bash
free-underway-data check --config ~/free_underway_data.yaml
```

```
free-underway-data check: voyage MYVOYAGE01, products sea_ice, sst_mur, chlorophyll_noaa20, argo, argo_bgc, drifters
  voyage folder /data/voyages/MYVOYAGE01: exists
  state file /home/ops/.local/state/free_underway_data/state.json: its folder is writable
  position: -60.1000, 140.2000 at 2026-11-29 06:42Z
  sea_ice: ok
  ...
```

Tested against a small stand-in web server that answers `{"cruiseID": "MYVOYAGE01"}`, and on 2026-11-29 against a real OpenVDM on a ship. If the address answers
something else, for example a login page, the run says exactly that and writes nothing (exit 1):

```
free-underway-data: nothing written: OpenVDM getCruiseID answered without a cruiseID: '<html>login</html>\n'
```

If the address cannot be reached the message is `nothing written: HTTPConnectionPool(host=..., port=...): Max retries exceeded ... Connection refused`.
Test your own address in a browser or with `curl http://openvdm.example/api/warehouse/getCruiseID` first.

### 2. A ship with OpenRVDAS and an InfluxDB position (experimental)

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
      ...

accounts:
  env_file: ~/.free_underway_data.env    # holds the line INFLUX_TOKEN=...
```

The query must return one table with the columns `_time`, `latitude` and `longitude`, oldest first (the full query is in
[the adapters page](../adapters.md)); try it in InfluxDB's own data explorer first. The token goes in the account file, never
in the configuration ([Credentials](credentials.md)).

```
free-underway-data check: voyage MYVOYAGE01, products sea_ice, sst_mur, argo, drifters
  voyage folder /data/voyages/MYVOYAGE01: exists
  state file /home/ops/.local/state/free_underway_data/state.json: its folder is writable
  position: -60.1000, 140.2000 at 2026-11-29 06:54Z
  sea_ice: ok
  ...
```

Tested against a stand-in server that answers the Flux query with one row. **Not tested here: a real InfluxDB.** With a real server
the faults to expect are a wrong organisation or a token that may not read that bucket (the tool's message begins
`position query to InfluxDB failed:`), and a query that does not return the three columns (`the Flux query must return the columns
_time, latitude and longitude`). These two messages are from reading the code; they were not seen here.

### 3. A ship with only a CSV and a fixed voyage name

```yaml
voyage:
  source: fixed
  id: "MYVOYAGE01"

position:
  source: csv
  path: "/data/MYVOYAGE01/gps_log.csv"
  columns: {time: timestamp, latitude: lat, longitude: lon}
  time_format: "%Y-%m-%dT%H:%M:%SZ"
  max_age_hours: 6
```

```
free-underway-data check: voyage MYVOYAGE01, products sea_ice, sst_mur, chlorophyll_noaa20, argo
  voyage folder /data/MYVOYAGE01: exists
  state file /home/ops/.local/state/free_underway_data/state.json: its folder is writable
  position: -55.5000, 150.2500 at 2026-11-29 06:54Z
  sea_ice: ok
  sst_mur: ok
  chlorophyll_noaa20: ok
  argo: ok
```

Run against a real file. The time format must match the file exactly. A line the tool cannot read is skipped; if no line can be read it says
`no valid position in the tail of ...` (seen here with a latitude that was not a number).

### 4. A ship with nothing: a fixed position

This is `examples/fake_ship/config.yaml`; follow `examples/fake_ship/README.md`.

```
free-underway-data check: voyage FAKE01, products sea_ice, sst_mur, chlorophyll_noaa20, argo, argo_bgc, drifters
  voyage folder ./out/FAKE01: exists
  state file ./state.json: its folder is writable
  position: -60.0000, 140.0000 at 2026-11-29 10:42Z
  sea_ice: ok
  sst_mur: ok
  chlorophyll_noaa20: ok
  argo: ok
  argo_bgc: ok
  drifters: ok
```

## ERDDAP: serve the sidecar CSV files

An ERDDAP server can serve each product's CSV files as a table. **This is an example, not tested here** (no ERDDAP server was
available). Whoever runs your ERDDAP should build the real entry with ERDDAP's own `GenerateDatasets.xml` program, pointing it at the
folder, and check the result in ERDDAP's data page. The example below shows the shape for `sst_mur`; the other products work the same
way with their own folder and columns (`docs/products.md`).

```xml
<dataset type="EDDTableFromAsciiFiles" datasetID="fud_sst_mur_MYVOYAGE01" active="true">
  <reloadEveryNMinutes>180</reloadEveryNMinutes>
  <fileDir>/data/voyages/MYVOYAGE01/satellite_and_argo_data/noaa_coastwatch/sst_mur/</fileDir>
  <fileNameRegex>sst_mur_.*\.csv</fileNameRegex>
  <recursive>false</recursive>
  <columnNamesRow>1</columnNamesRow>
  <firstDataRow>2</firstDataRow>
  <sortFilesBySourceNames>ship_time_utc</sortFilesBySourceNames>
  <addAttributes>
    <att name="cdm_data_type">Point</att>
    <att name="infoUrl">https://example.org/free_underway_data</att>
    <att name="institution">Example Institute</att>
    <att name="sourceUrl">(local files)</att>
    <att name="title">MUR sea surface temperature at the position of RV Example (not a ship measurement)</att>
    <att name="summary">Satellite sea surface temperature sampled at the ship's position. Not a ship measurement.</att>
  </addAttributes>
  <dataVariable><sourceName>ship_time_utc</sourceName><destinationName>time</destinationName><dataType>String</dataType>
    <addAttributes><att name="units">yyyy-MM-dd'T'HH:mm:ss'Z'</att></addAttributes></dataVariable>
  <dataVariable><sourceName>ship_latitude</sourceName><destinationName>latitude</destinationName><dataType>double</dataType>
    <addAttributes><att name="units">degrees_north</att></addAttributes></dataVariable>
  <dataVariable><sourceName>ship_longitude</sourceName><destinationName>longitude</destinationName><dataType>double</dataType>
    <addAttributes><att name="units">degrees_east</att></addAttributes></dataVariable>
  <dataVariable><sourceName>sst_degC</sourceName><dataType>double</dataType>
    <addAttributes><att name="units">degree_C</att></addAttributes></dataVariable>
  <dataVariable><sourceName>product_age_days</sourceName><dataType>double</dataType>
    <addAttributes><att name="units">days</att></addAttributes></dataVariable>
</dataset>
```

Keep the title and summary honest: these are not ship measurements. Keep `product_age_days` as a variable. Put the title and
the attribution lines from [Terms of use](../terms.md) in the dataset's description.

## InfluxDB and Grafana: write the same rows into a bucket

The tool can write every row it writes to a CSV file into InfluxDB 2 as well, so a dashboard can put satellite values beside the
ship's own sensors. The CSV files stay the record. Add this block to the configuration, and put the token in the account file
(`INFLUX_TOKEN=...`; [Credentials](credentials.md)):

```yaml
output:
  root: /data/voyages
  netcdf: true
  influx:
    enabled: true
    url: http://influx.example:8086
    org: MYORG
    bucket: satellite_context
    token_env: INFLUX_TOKEN
```

The bucket must exist already and the token must be allowed to write to it. Tested against a stand-in server that answers like
InfluxDB's write interface: the next run adds `influx ok: 2013 point(s)` to the summary line. **Not tested here: a real InfluxDB.**
Check on your server with a one-line query in its data explorer, for example `from(bucket:"satellite_context") |> range(start:-1d) |> limit(n:5)`.

Two things to know (both found by testing):

- If the token variable is empty or not set, the run **does not complain and does not write to InfluxDB**: the word `influx` is missing
  from the summary line. `backfill` does complain: `influx backfill failed: the InfluxDB token variable INFLUX_TOKEN is not set`.
- A failed write (wrong token, server down) is reported on the summary line (`influx error: ... HTTP 401 ...`) and **does not change the
  exit code** (the CSV files are written either way). To fill the bucket from the files afterwards use `backfill`
  ([Recover and rebuild](recover-and-rebuild.md)).

The layout (measurements, tags, fields) is described at the top of `src/free_underway_data/sinks/influx.py`. For Grafana, add the
bucket as a data source and choose the measurement (for example `sst_mur`, field `sst_degC`).

## Joining to the ship's own product

The tool never changes the merged underway file. To put a satellite value in the same table as the ship's measurements, join the two
yourself. The recipe (pandas and xarray, with the tolerance and the rules for Argo and drifters) is in
[the merge cookbook](../merge-cookbook.md). Read its first section ("what a context value is") before you join anything.

## How to check it worked

- [ ] `check` shows `exists` for the voyage folder, a recent position, and `ok` for each product.
- [ ] The `touch` test in step 1 printed `writable` as the user that runs the schedule (use `sudo -u <that user>` if it is not you).
- [ ] `date -u` is right.
- [ ] The summary line of a real run ends `downloaded` with a number you can live with (step 4).
- [ ] If you use InfluxDB or ERDDAP: the data shows up there, and its title says it is not a ship measurement.

## If it goes wrong

| What you see | What to do | Where to look |
|---|---|---|
| `nothing to do yet: ... does not exist; not creating it` | The voyage folder does not exist. This is normal before a voyage; if the voyage is under way, the folder or `output.root` or the voyage name is wrong. Exit code 0. | `check` |
| `nothing written: voyage command exit 1` (or another number) | The command in `voyage.run` failed. Run it by hand as the same user. | the command itself |
| `... is not a voyage ID (letters, digits and underscore only)` | The name has a dash, a space or a dot. Voyage IDs may contain only letters, digits and underscore. | the name |
| `position: PROBLEM: ... columns (...) not all in the header` | A column name in `position.columns` is not in the file's first line. Compare letter by letter. | `head -n 1 <the position file>` |
| `position: PROBLEM: ... is N h old (limit 3 h)` | The file is not being updated, the clock is wrong, or `max_age_hours` is too small for how often it is written. | `date -u`, the file's last line |
| `nothing written: cannot write to /data/voyages/MYVOYAGE01/satellite_and_argo_data: Permission denied` (exit 1) | The user running the job cannot write in the voyage folder (step 1). `check` says `voyage folder ...: exists but is NOT writable`. | `ls -ld /data/voyages/MYVOYAGE01` |
| `ProxyError` for every product | The proxy is wrong or down (step 3). | the proxy setting |
