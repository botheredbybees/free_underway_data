# Joining the context to your own underway product

`free_underway_data` never changes your merged underway file. It writes its own files beside it. If you want the satellite,
model or Argo value in the same table as your ship's measurements, you join the two tables yourself. This page shows how,
with pandas (for the CSV files) and xarray (for the NetCDF files). Both are free Python packages. If you use R, MATLAB or
Excel the idea is the same: for each row of your table, find the newest context row at or before it, and refuse the match if
it is too old.

## Read this first: what a context value is

- A satellite or model value is a **daily or coarser field**. A `sst_mur` row sampled at 12:00 describes the sea surface
  temperature of one day a day or two earlier. It does not change from minute to minute, and it is not what your
  thermosalinograph measured.
- Every row has `product_valid_time_utc` (or `product_valid_date`) and `product_age_days`. Keep them. They are how a reader knows
  what the number is.
- The ship moves between runs. A row says where the ship was when it was sampled (`ship_latitude`, `ship_longitude`). If the
  ship has steamed 100 km since, the row is no longer about where the ship is now. Keep the match tolerance small enough that
  this does not matter to you.
- An **Argo profile is not a time series at the ship**. It is one profile of one float, taken at its own place and time
  (`profile_latitude`, `profile_longitude`, `profile_time_utc`), up to hundreds of kilometres away
  (`distance_km`). Do not join Argo to your ship's table by time. Use it as a separate table, for example to plot
  the nearby profiles beside your CTD casts. Drifters are the same: one buoy, one observation, at its own place and time.
- An empty value means no value (cloud, ice, no pass). After a join it stays empty (NaN). Do not fill it in.

The join below suits the position-sampled products: `sea_ice`, `sst_mur`, `chlorophyll_noaa20`, `sst_ostia`,
`chlorophyll_copernicus`, `currents_sea_level` and `waves`.

## pandas: `merge_asof`

`merge_asof` joins each row of the left table to the nearest row of the right table by time. With `direction="backward"` the
right row is the newest one at or before the left row, and `tolerance` is how far back it may be. A right row that is
older than the tolerance is not used, and the left row gets empty (NaN) values.

The snippet below makes its own two small tables, so you can run it as it is. The first is a 1-minute merged underway
product (here only a temperature). The second is a sidecar table with two rows, as in `sst_mur_<date>.csv`. The tolerance is
4 hours. The last part of the merged table is more than 4 hours after the newest sidecar row, so it must come out empty.

<!-- test:pandas -->
```python
import pandas as pd

# 1. Your merged product: one row a minute, from 00:00 to 08:00 UTC.
minutes = pd.date_range("2026-11-29 00:00", "2026-11-29 08:00", freq="min")
merged = pd.DataFrame({"time": minutes, "tsg_temperature": 4.0})

# 2. A sidecar table, as read from a daily CSV file: two runs, three hours apart.
sidecar = pd.DataFrame({
    "ship_time_utc": pd.to_datetime(["2026-11-29 00:00", "2026-11-29 03:00"]),
    "product_valid_time_utc": pd.to_datetime(["2026-11-27 09:00", "2026-11-27 09:00"]),
    "product_age_days": [2.0, 2.12],
    "sst_degC": [0.28, 0.30],
})

# merge_asof wants both time columns sorted and of the same type.
merged["time"] = merged["time"].astype("datetime64[ns]")
sidecar["ship_time_utc"] = sidecar["ship_time_utc"].astype("datetime64[ns]")

joined = pd.merge_asof(
    merged.sort_values("time"),
    sidecar.sort_values("ship_time_utc"),
    left_on="time",
    right_on="ship_time_utc",
    direction="backward",             # the newest sidecar row at or before this minute
    tolerance=pd.Timedelta("4h"),     # but not older than 4 hours
)

# Keep the age: how long before this minute the sidecar row was sampled, and how old the satellite field already was.
joined["context_sampled_hours_before"] = (joined["time"] - joined["ship_time_utc"]).dt.total_seconds() / 3600

# The age columns came through.
assert "product_age_days" in joined.columns
assert "context_sampled_hours_before" in joined.columns
# At 02:59 the 00:00 row is used; at 03:00 the 03:00 row.
at = joined.set_index("time")
assert at.loc["2026-11-29 02:59", "sst_degC"] == 0.28
assert at.loc["2026-11-29 03:00", "sst_degC"] == 0.30
# 07:00 is exactly 4 hours after the newest row (still inside the tolerance); 07:01 is older, so it is empty.
assert at.loc["2026-11-29 07:00", "sst_degC"] == 0.30
assert pd.isna(at.loc["2026-11-29 07:01", "sst_degC"])
assert pd.isna(at.loc["2026-11-29 07:01", "product_age_days"])
# 00:00 to 07:00 have a value (421 minutes); 07:01 to 08:00 do not (60 minutes).
assert joined["sst_degC"].notna().sum() == 421
pd.set_option("display.width", 200)
pd.set_option("display.max_columns", 20)
print(joined.loc[[0, 179, 180, 420, 421], ["time", "tsg_temperature", "sst_degC", "product_age_days", "context_sampled_hours_before"]])
```

What it prints (the row numbers 0, 179, 180, 420 and 421 are 00:00, 02:59, 03:00, 07:00 and 07:01):

```
                   time  tsg_temperature  sst_degC  product_age_days  context_sampled_hours_before
0   2026-11-29 00:00:00              4.0      0.28              2.00                      0.000000
179 2026-11-29 02:59:00              4.0      0.28              2.00                      2.983333
180 2026-11-29 03:00:00              4.0      0.30              2.12                      0.000000
420 2026-11-29 07:00:00              4.0      0.30              2.12                      4.000000
421 2026-11-29 07:01:00              4.0       NaN               NaN                           NaN
```

You need `pandas` (`pip install pandas`). This snippet is run by the test suite, so it stays correct.

### With your own files

Replace the two tables with your files. Read all the daily CSV files of the product and join them as one table. Times in
the sidecar files end in `Z` (UTC). Make your own time column UTC too, so the two have the same type. This version was run
by hand on the fake-ship files and a made-up merged file; the test suite does not run it.

```python
import glob
import pandas as pd

folder = "/data/voyages/MYVOYAGE01/satellite_and_argo_data"
files = sorted(glob.glob(f"{folder}/noaa_coastwatch/sst_mur/sst_mur_*.csv"))
sidecar = pd.concat((pd.read_csv(f) for f in files), ignore_index=True)
sidecar["ship_time_utc"] = pd.to_datetime(sidecar["ship_time_utc"], utc=True).astype("datetime64[ns, UTC]")

merged = pd.read_csv("/data/voyages/MYVOYAGE01/underway/merged_1min.csv")
merged["time"] = pd.to_datetime(merged["time_utc"], utc=True).astype("datetime64[ns, UTC]")   # your time column

joined = pd.merge_asof(merged.sort_values("time"), sidecar.sort_values("ship_time_utc"),
                       left_on="time", right_on="ship_time_utc", direction="backward", tolerance=pd.Timedelta("4h"))
```

Choosing the tolerance: the sidecar job usually runs every three hours, so 4 hours leaves room for one missed run. Use a larger
number only if you accept that the ship may have moved far from where the value was sampled.

Two runs can share one `ship_time_utc` (for example after a re-run). `merge_asof` then uses the later one in the sorted
table. If you want one row per time, run `sidecar = sidecar.drop_duplicates("ship_time_utc", keep="last")` first.

### Choosing which columns to keep

The sidecar tables contain `run_time_utc`, `ship_latitude`, `ship_longitude` and `source` as well. To keep your table narrow,
select the columns before the join, and always keep the value, `product_age_days`, and the valid time:

```python
keep = ["ship_time_utc", "product_valid_time_utc", "product_age_days", "sst_degC", "sst_box_mean_degC"]
sidecar = sidecar[keep]
```

## xarray: `sel` with `method="nearest"`

The NetCDF files have one entry per run on a dimension called `obs`. `time` is a variable on that dimension, not an index, on
purpose: two runs can share a time, and an index must not repeat. To select by time, make `time` the index first. Drop
repeated times, then use `sel` with `method="nearest"` and a tolerance:

```python
import pandas as pd
import xarray as xr

ds = xr.open_dataset("/data/voyages/MYVOYAGE01/satellite_and_argo_data/netcdf/sst_mur_MYVOYAGE01.nc")
ds = ds.swap_dims({"obs": "time"}).drop_duplicates("time")

# One time: the nearest run, but not further than 2 hours away. No run that close raises KeyError.
try:
    one = ds.sel(time="2026-11-29T07:00", method="nearest", tolerance=pd.Timedelta("2h"))
    print(float(one["sst"]), float(one["product_age_days"]))
except KeyError:
    print("no run within 2 hours")

# Many times (your 1-minute times): reindex gives NaN, not an error, where no run is close enough.
times = pd.date_range("2026-11-29 00:00", "2026-11-29 08:00", freq="min")
matched = ds[["sst", "product_age_days"]].reindex(time=times, method="nearest", tolerance=pd.Timedelta("2h"))
```

xarray shows every stored value, including one outside the file's `valid_min`/`valid_max`; `netCDF4.Dataset` hides such a value unless you call `set_auto_mask(False)` (see "NetCDF files" in [products](products.md)).

`method="nearest"` looks both ways in time. That is fine for a quick look. For a table that you publish, prefer the
`backward` rule of the pandas example above, so no row is given a value that was sampled after it.

This xarray snippet is not run by the test suite. It was run by hand once, against the `sst_mur` file that the fake-ship
walk-through (`examples/fake_ship`) wrote. For 07:00 it gave the nearest run's value and age (`0.281` degrees and `1.88` days),
for 12:00 it printed `no run within 2 hours`, and `reindex` over 481 one-minute times gave a value for 232 of them and
NaN for the rest. You need `xarray` and `netCDF4` (`pip install xarray netCDF4`; the `[all]` install already has `netCDF4`).
