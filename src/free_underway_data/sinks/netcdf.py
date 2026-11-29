"""Build CF NetCDF files from the sidecar CSVs. The CSVs are the record; these files are rebuilt from them."""
import csv
import datetime as dt
import glob
import math
import os

import numpy as np

from .. import __version__
from ..registry import FILES
from . import nc_specs

TIME_UNITS = "seconds since 1970-01-01T00:00:00Z"
EPOCH = dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc)


def read_family(folder, sub):
    """The daily CSVs of one product, oldest file first, as dict rows."""
    subdir, prefix = FILES[sub]
    rows = []
    for path in sorted(glob.glob(os.path.join(folder, subdir, f"{prefix}_*.csv"))):
        with open(path, newline="") as f:
            rows.extend(csv.DictReader(f))
    return rows


def to_seconds(text):
    text = (text or "").strip()
    if not text:
        return math.nan
    if len(text) == 10:
        text += "T00:00:00Z"
    return (dt.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc) - EPOCH).total_seconds()


def to_float(text):
    text = (text or "").strip()
    return float(text) if text else math.nan


def global_attributes(ds, meta, voyage, title, times, lats, lons, featuretype):
    good = [t for t in times if not math.isnan(t)]
    ds.Conventions = "CF-1.8, ACDD-1.3"
    ds.title = title
    ds.summary = ("Satellite, model or Argo context sampled at the ship's position. These are not ship measurements: "
                  "see product_age_days and source. Empty values are missing, never interpolated.")
    ds.featureType = featuretype
    ds.institution = meta.get("institution", "")
    ds.creator_name = meta.get("creator_name", "")
    ds.platform = meta.get("platform", "")
    ds.id = voyage
    ds.history = f"{dt.datetime.now(dt.timezone.utc):%Y-%m-%dT%H:%M:%SZ} built from the sidecar CSV files by free_underway_data {__version__}"
    ds.source = "free_underway_data"
    if good:
        ds.time_coverage_start = (EPOCH + dt.timedelta(seconds=min(good))).strftime("%Y-%m-%dT%H:%M:%SZ")
        ds.time_coverage_end = (EPOCH + dt.timedelta(seconds=max(good))).strftime("%Y-%m-%dT%H:%M:%SZ")
    gl = [x for x in lats if not math.isnan(x)]
    gn = [x for x in lons if not math.isnan(x)]
    if gl and gn:
        ds.geospatial_lat_min, ds.geospatial_lat_max = min(gl), max(gl)
        ds.geospatial_lon_min, ds.geospatial_lon_max = min(gn), max(gn)


def char_scalar(ds, name, text, dimname, **attrs):
    """A scalar string stored as a character array (the form every NetCDF reader understands)."""
    import netCDF4
    width = max(len(text), 1)
    ds.createDimension(dimname, width)
    v = ds.createVariable(name, "S1", (dimname,))
    v[:] = netCDF4.stringtochar(np.array([text.ljust(width)], dtype=f"S{width}"))[0]
    for k, val in attrs.items():
        setattr(v, k, val)


def set_var_attrs(v, units, long_name, standard_name=None, valid_min=None, valid_max=None):
    v.units, v.long_name = units, long_name
    if standard_name:
        v.standard_name = standard_name
    if valid_min is not None:
        v.valid_min, v.valid_max = v.dtype.type(valid_min), v.dtype.type(valid_max)   # CF wants them in the variable's own type


def build_trajectory(path, voyage, product, rows, meta):
    import netCDF4
    spec = nc_specs.TRAJECTORY_SPECS[product]
    rows = sorted(rows, key=lambda r: r["ship_time_utc"])
    n = len(rows)
    times = [to_seconds(r["ship_time_utc"]) for r in rows]
    lats = [to_float(r["ship_latitude"]) for r in rows]
    lons = [to_float(r["ship_longitude"]) for r in rows]
    tmp = path + ".tmp"
    with netCDF4.Dataset(tmp, "w", format="NETCDF4") as ds:
        ds.createDimension("obs", n)
        t = ds.createVariable("time", "f8", ("obs",))
        t[:] = times
        t.standard_name, t.long_name, t.units, t.calendar, t.axis = "time", "time of the ship position (UTC)", TIME_UNITS, "standard", "T"
        for name, vals, std, units, axis in (("latitude", lats, "latitude", "degrees_north", "Y"), ("longitude", lons, "longitude", "degrees_east", "X")):
            v = ds.createVariable(name, "f8", ("obs",), fill_value=math.nan)
            v[:] = vals
            v.standard_name, v.long_name, v.units, v.axis = std, f"ship {name}", units, axis
        char_scalar(ds, "trajectory", voyage, "voyage_strlen", cf_role="trajectory_id", long_name="voyage")
        vt = ds.createVariable("product_valid_time", "f8", ("obs",), fill_value=math.nan)
        vt[:] = [to_seconds(r.get(spec["valid_time_col"])) for r in rows]
        vt.units, vt.long_name, vt.calendar = TIME_UNITS, "time the product is valid for (UTC)", "standard"
        vt.coordinates = "time latitude longitude"
        age = ds.createVariable("product_age_days", "f8", ("obs",), fill_value=math.nan)
        age[:] = [to_float(r.get("product_age_days")) for r in rows]
        age.units, age.long_name = "days", "age of the product when sampled"
        age.coordinates = "time latitude longitude"
        texts = [r.get("source", "") or "" for r in rows]
        width = max([len(x) for x in texts] + [1])
        ds.createDimension("source_strlen", width)
        src = ds.createVariable("source", "S1", ("obs", "source_strlen"))
        src[:] = netCDF4.stringtochar(np.array(texts, dtype=f"S{width}"))     # fixed-width characters: the CF checker rejects NetCDF-4 strings
        src.long_name = "data source"
        src.coordinates = "time latitude longitude"
        for col, name, dtype, units, long_name, std, vmin, vmax in spec["vars"]:
            v = ds.createVariable(name, dtype, ("obs",), fill_value=math.nan)
            v[:] = [to_float(r.get(col)) for r in rows]
            set_var_attrs(v, units, long_name, std, vmin, vmax)
            v.coordinates = "time latitude longitude"
        global_attributes(ds, meta, voyage, spec["title"], times, lats, lons, "trajectory")
    os.replace(tmp, path)
    return path


def build_other(folder, voyage, product, meta, outdir):
    """Argo and drifters: added in a later task."""
    return None


def build_product(folder, voyage, product, meta):
    """Build one product's NetCDF file from its CSVs; None when there are no rows yet."""
    outdir = os.path.join(folder, "netcdf")
    if product not in nc_specs.TRAJECTORY_SPECS:
        return build_other(folder, voyage, product, meta, outdir)
    rows = read_family(folder, product)
    if not rows:
        return None
    os.makedirs(outdir, exist_ok=True)
    return build_trajectory(os.path.join(outdir, f"{product}_{voyage}.nc"), voyage, product, rows, meta)


def _folder(cfg, voyage):
    return os.path.join(cfg.output["root"], voyage, cfg.output["folder"])


def build_all(cfg, voyage, names, now):
    """Build the file of every named product that has CSV rows; the paths written."""
    folder = _folder(cfg, voyage)
    paths = []
    for name in names:
        path = build_product(folder, voyage, name, cfg.metadata)
        if path:
            paths.append(path)
    return paths


def build_command(cfg, voyage, names, now):
    """The `netcdf` command: rebuild the files from the CSVs. Exit 0, or 1 when netCDF4 is not installed."""
    try:
        import netCDF4  # noqa: F401
    except ImportError:
        print("free_underway_data[netcdf]: the netCDF4 package is not installed; run: pip install free_underway_data[netcdf]")
        return 1
    paths = build_all(cfg, voyage, names, now)
    if not paths:
        print(f"free-underway-data {voyage}: no data yet, no NetCDF files written")
        return 0
    print(f"free-underway-data {voyage}: wrote {len(paths)} NetCDF file(s)")
    for p in paths:
        print(f"  {p}")
    return 0


def build_after_run(cfg, voyage, names, now):
    """Called after a run: never raises; 'ok: N file(s)' or 'error: why'."""
    try:
        return f"ok: {len(build_all(cfg, voyage, names, now))} file(s)"
    except ImportError:
        return "error: free_underway_data[netcdf] needs the netCDF4 package (pip install free_underway_data[netcdf])"
    except Exception as e:
        return f"error: {type(e).__name__}: {e}"
