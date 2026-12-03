# SOP: Operate and monitor free_underway_data

Who: Data officer
Time: The daily look takes 2 minutes. The weekly look takes 10 minutes.

## Purpose

Know, quickly and without guessing, whether the scheduled runs are happening, whether the data looks normal, and what a
message in the log means.

## When to use it

- Every day (or every watch change) for the daily look.
- Once a week for the weekly look.
- When someone asks "is the satellite data running?"

When the daily look finds something wrong, go to [Troubleshoot](troubleshoot.md).

## Before you start

You need to know where three things are (the examples in these SOPs use these names):

| Thing | Example | What it is |
|---|---|---|
| The log | `~/free_underway_data.log` | One line for every scheduled run |
| The state file | `~/.local/state/free_underway_data/state.json` | The tool's memory; its `status` block says how each product did the last time |
| The configuration | `~/free_underway_data.yaml` | Your settings |

### What normal looks like

The tool writes one row per product per run, and each row says how old the satellite or model field was. Most of "something looks
empty" is normal. This table is the reference (more in [the products page](../products.md)):

| Product | Usual age of the data (`product_age_days`) | Often empty or absent, and that is fine |
|---|---|---|
| `sea_ice` | About 1 to 2.5 days (the newest daily map on the server) | The concentration is empty where the ship is outside the map or on land; the distance to the ice edge is still given |
| `sst_mur` | About 2 days (can lag a few days) | Empty only inside sea ice or at the very edge of coverage |
| `chlorophyll_noaa20` | Days to weeks (11.8 days in the test run) | **The value is often empty** (cloud, low sun, ice). The box mean may be there when the centre cell is empty. Not a fault |
| `argo` | Profiles are a few hours to two days old when first listed | **No new profiles in most runs** (`ok: 0 row(s)`). Each profile is listed once. A run may write at most 40 new profiles; the rest follow |
| `argo_bgc` | As `argo` | **Usually `ok: 0 row(s)`**, and often no file at all for days |
| `drifters` | Hours | **Often no file at all**: no buoy within 500 km of the ship |
| `currents_sea_level`, `waves`, `chlorophyll_copernicus`, `sst_ostia` | See `docs/products.md` | Need the account; run end to end once on a ship's computer (2026-11-29, near Tasmania), not yet far south |

A bad value is not the same as an empty one: an empty value means "no value", never zero. The Argo quality flags (`_qc` columns)
are copied as they come; values flagged 3 or 4 are in the files on purpose ([the products page](../products.md)).

### The log line

With the run script from [Install](install.md) (step 12) each run writes one line to the log:

```
2026-11-29T06:55:17Z exit 0: free-underway-data MYVOYAGE01: sea_ice ok: 1 row(s); sst_mur ok: 1 row(s); chlorophyll_noaa20 ok: 1 row(s); argo ok: 0 row(s); argo_bgc ok: 0 row(s); drifters ok: 0 row(s); netcdf ok: 4 file(s); downloaded 10 KB (not counting the Copernicus tool)
```

Read it from left to right:

| Part | Meaning |
|---|---|
| `2026-11-29T06:55:17Z` | When the script ended (UTC). Added by the run script, not by the tool |
| `exit 0` | The exit code (below) |
| `free-underway-data MYVOYAGE01:` | The voyage this run worked on |
| `sea_ice ok: 1 row(s)` | The product worked and wrote 1 row |
| `waves error: <why>` | The product failed; the reason follows. The other products still ran |
| `[ ... ]` after `ok: N row(s)` | A note, for example a new Argo float type, or `3 observation(s) dropped: position jumps away from the drifter's own track` |
| `influx ok: 2013 point(s)` / `influx error: ...` / `influx skipped: the token variable INFLUX_TOKEN is not set` | The InfluxDB write, only if InfluxDB output is on. `skipped` means the token variable is empty or not set, so nothing was sent (the CSV files are written); `check` says the same |
| `netcdf ok: 4 file(s)` / `netcdf error: ...` / `warning: N variable(s) have values outside their valid range` / `warning: N malformed CSV row(s) skipped` | The NetCDF build, only if `output.netcdf: true`. The warnings are information (the value is in the file, though some readers hide it): see [Troubleshoot](troubleshoot.md). The second one means a CSV line with the wrong number of fields (usually cut off by a power cut) was left out: [Recover and rebuild](recover-and-rebuild.md), Case 4 |
| `downloaded 10 KB` | What this run downloaded (not counting the Copernicus tool) |

The tool's other messages start with `free-underway-data:` and have no product list: `nothing to do yet: ...` (exit 0),
`nothing written: ...` (exit 1; this includes `nothing written: cannot write to <folder>: Permission denied` when the output folder cannot be written), `configuration error:` and a list (exit 2; this includes a misspelled setting such as `- output.netcdff is not a known setting (known: ...)`), `this voyage is skipped (skip_voyages), nothing written` (exit 0).

### The exit codes

| Code | Meaning |
|---|---|
| 0 | The position was read and at least one product worked, **or** there is nothing to do yet, **or** the voyage is skipped |
| 1 | The run did not work: no usable position, the voyage could not be found, or every product failed |
| 2 | The configuration or the command line is wrong |

**Exit 0 does not mean every product worked.** With five of six products failing and one fine, the exit code is still 0. A failed
or skipped InfluxDB write or a failed NetCDF build also leaves it at 0. That is why the daily look reads the line and not just the code.

### The state file's `status` block

Each product has an entry in the state file's `status` block: when it last ran, when it last worked, and the last error. This
one-line command prints it in plain words:

```bash
python3 -c "import json,sys; s=json.load(open(sys.argv[1]))['status']; [print(k.ljust(20), v.get('last_success'), v.get('error') or 'no error') for k,v in sorted(s.items())]" ~/.local/state/free_underway_data/state.json
```

```
argo                 2026-11-29T06:48:29Z no error
argo_bgc             2026-11-29T06:48:29Z no error
chlorophyll_noaa20   2026-11-29T06:48:29Z no error
drifters             2026-11-29T06:48:29Z no error
sea_ice              2026-11-29T06:48:29Z no error
sst_mur              2026-11-29T06:48:29Z no error
```

The second column is the time (UTC) the product last worked. A product whose time is more than about 12 hours old, or whose last
column shows an error, needs attention. Only real runs write the state file: a `--dry-run` does not change it. The status is also kept
per product when another product fails, so one failing product never hides the others.

## Steps

### The daily look

1. Read the end of the log:

   ```bash
   tail -n 4 ~/free_underway_data.log
   ```

   You want lines about three hours apart, each `exit 0`, no `error`.

2. Look for errors in the last day:

   ```bash
   grep -c " error" ~/free_underway_data.log
   grep " error" ~/free_underway_data.log | tail -n 3 | cut -c1-200
   ```

   The first command counts them (a number; it counts the whole log, so it only tells you "none" or "some"). The second shows the latest.
   A product failing once is usually the data server being busy. The same product failing in every run is a fault.

3. If the lines have stopped, or an error keeps coming back, run the check:

   ```bash
   ~/fud-venv/bin/free-underway-data check --config ~/free_underway_data.yaml
   ```

   Every line should be `exists` or `ok` (see [Install](install.md), step 8).

### The weekly look

4. Print the status block (the command above) and confirm every product worked in the last 12 hours.

5. Look at the newest day file of each product, and check the age:

   ```bash
   tail -n 2 /data/voyages/MYVOYAGE01/satellite_and_argo_data/noaa_coastwatch/sst_mur/sst_mur_$(date -u +%F).csv | cut -c1-150
   ```

   The `product_age_days` column (the 6th) should be about 1 to 3 for `sst_mur`. If it keeps growing, the data server's copy is stuck:
   not your fault, but note it.

6. See how much disk the files use, and that the disk is not filling up:

   ```bash
   du -sh /data/voyages/MYVOYAGE01/satellite_and_argo_data
   df -h /data/voyages
   ```

   Measured sizes: a row of a position-sampled product is about 0.9 KB, so a quiet day (8 runs, 3 products, no Argo) adds roughly 20 KB.
   An Argo profile adds about 350 KB (the file of its levels is the large one). A voyage with a lot of Argo traffic adds a few
   megabytes a day, and the NetCDF files are about the same size again. The cache keeps about one 1 MB sea ice map per hemisphere
   per day and the tool deletes them after 7 days. The log grows by about 3 KB a day; it does not need rotating within a voyage.

7. Look at the project's weekly test. A computer outside the ship calls every data source once a week (Mondays, 06:00 UTC) and opens an
   issue called `Weekly live smoke test failed <date>` when a source is down or has changed (it lists the failed tests, adds a comment when the next run fails too, and closes itself when a run passes). Look at the issues on the repository's
   web page (`https://github.com/botheredbybees/free_underway_data/issues`). Tested from a ship computer on 2026-11-29: the issues page answered. An open issue explains an `error:` that appears in every run of that product, and means you
   should wait for a fixed version ([Update](update.md)) rather than change anything.

### Optional: a dead-man's switch

A "dead man's switch" is a monitoring web address that expects a visit every few hours and sends an alarm to someone when it does
not get one. It tells you the schedule stopped (computer off, cron removed), which nothing on the computer can tell you. You need
an address from a monitoring service (not covered here; the address below is an example). Add this to the run script
(`~/run_free_underway_data.sh`, [Install](install.md) step 12), between the `echo` line and `exit $rc`:

```
case "$out" in
  *error*) ;;
  *) if [ $rc -eq 0 ]; then curl -fsS -m 10 --retry 3 -o /dev/null https://monitor.example/ping/EXAMPLE-ID; fi ;;
esac
```

The visit is made only when the exit code is 0 and no product reported an error. The logic was tested with a local web address (it
printed `pinged` after a clean run, and made no visit after a failed one). **Not tested here: a real monitoring service.** Set the
service's expected interval to a little more than the three-hour schedule (for example 4 hours), so one slow run does not raise the alarm.

## How to check it worked

- [ ] The log has a new line every three hours, each `exit 0`.
- [ ] No product has said `error` in the last day (or you know why).
- [ ] The status block shows a recent time for every product.
- [ ] The disk is not filling up.

## If it goes wrong

| What you see | What to do | Where to look |
|---|---|---|
| No new log line for more than three and a half hours | The schedule stopped, the computer was off, or the script is failing before the tool starts. `crontab -l`; `date -u`; run `~/run_free_underway_data.sh` by hand. | [Troubleshoot](troubleshoot.md), "cron runs but writes nothing" |
| `exit 1` in every line | Read the words after it. A stale position, a missing folder or no internet. | [Troubleshoot](troubleshoot.md) |
| `exit 0` but one product says `error:` every time | A source changed or is down, or an account is wrong. | [Troubleshoot](troubleshoot.md); the project's issues |
| `exit 0` but a product's `last_success` is old in the status block | The product has been failing for a while; the lines in the log show why. | the log, the status block |
| `nothing to do yet:` on every line during a voyage | The voyage folder or the position file does not exist where the configuration says. | `check` |
| The disk is nearly full | Send the finished days ashore ([Send the outputs ashore](send-outputs-ashore.md)). Delete only what the shore team has confirmed. The cache folder can always be deleted. | `du -sh` |
