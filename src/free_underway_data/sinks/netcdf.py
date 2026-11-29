"""Build CF NetCDF files from the sidecar CSVs. The CSVs are the record; these files are rebuilt from them."""
import datetime as dt
import glob
import math
import os

import numpy as np

from .. import __version__
from ..registry import FILES
from ..util import Rows, read_csv_rows
from . import nc_specs

TIME_UNITS = "seconds since 1970-01-01T00:00:00Z"
EPOCH = dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc)


def read_family(folder, sub):
    """The daily CSVs of one product, oldest file first, as dict rows. A row with the wrong number of cells (a half-written
    line) is left out; `.malformed` on the result counts them."""
    subdir, prefix = FILES[sub]
    rows = Rows()
    for path in sorted(glob.glob(os.path.join(folder, subdir, f"{prefix}_*.csv"))):
        with open(path, newline="") as f:
            read_csv_rows(f, rows)
    return rows


def malformed_comment(malformed):
    return f"{malformed} malformed CSV row(s) were left out" if malformed else ""


def set_comment(ds, *parts):
    text = "; ".join(p for p in parts if p)
    if text:
        ds.comment = text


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


def to_chars(byte_strings, width):
    """Byte strings as a (count, width) array of single characters, padded with NUL.

    Plain numpy on purpose: `netCDF4.stringtochar` fails with an AttributeError in netCDF4 1.7.4 together with numpy 2.2 (seen on
    Python 3.10), and this does the same job without it."""
    packed = np.array(list(byte_strings), dtype=f"S{width}")
    return packed.view("S1").reshape(len(packed), width)


def char_scalar(ds, name, text, dimname, **attrs):
    """A scalar string stored as a character array (the form every NetCDF reader understands)."""
    raw = text.encode("utf-8")
    width = max(len(raw), 1)
    ds.createDimension(dimname, width)
    v = ds.createVariable(name, "S1", (dimname,))
    v[:] = to_chars([raw.ljust(width)], width)[0]
    for k, val in attrs.items():
        setattr(v, k, val)


def set_var_attrs(v, units, long_name, standard_name=None, valid_min=None, valid_max=None):
    v.units, v.long_name = units, long_name
    if standard_name:
        v.standard_name = standard_name
    if valid_min is not None:
        v.valid_min, v.valid_max = v.dtype.type(valid_min), v.dtype.type(valid_max)   # CF wants them in the variable's own type


def build_trajectory(path, voyage, product, rows, meta, malformed=0):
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
        texts = [(r.get("source", "") or "").encode("utf-8") for r in rows]
        width = max([len(x) for x in texts] + [1])
        ds.createDimension("source_strlen", width)
        src = ds.createVariable("source", "S1", ("obs", "source_strlen"))
        src[:] = to_chars(texts, width)     # fixed-width characters: the CF checker rejects NetCDF-4 strings
        src.long_name = "data source"
        src.coordinates = "time latitude longitude"
        for col, name, dtype, units, long_name, std, vmin, vmax in spec["vars"]:
            v = ds.createVariable(name, dtype, ("obs",), fill_value=math.nan)
            v[:] = [to_float(r.get(col)) for r in rows]
            set_var_attrs(v, units, long_name, std, vmin, vmax)
            v.coordinates = "time latitude longitude"
        global_attributes(ds, meta, voyage, spec["title"], times, lats, lons, "trajectory")
        set_comment(ds, malformed_comment(malformed))
    os.replace(tmp, path)
    return path


QC_FLAG_MEANINGS = "not_checked good probably_good probably_bad bad changed not_used not_used estimated missing"


def char_array(ds, name, texts, dim, **attrs):
    """One string per element of `dim`, stored as fixed-width characters (never NetCDF-4 variable-length strings)."""
    data = [(t or "").strip().encode("utf-8") for t in texts]
    width = max([len(b) for b in data] + [1])
    ds.createDimension(f"{name}_strlen", width)
    v = ds.createVariable(name, "S1", (dim, f"{name}_strlen"))
    v[:] = to_chars(data, width)
    for k, val in attrs.items():
        setattr(v, k, val)
    return v


def int_or_none(text):
    try:
        return int((text or "").strip())
    except ValueError:
        return None


def int_array(ds, name, texts, dim, long_name):
    """Integers from text; -1 (the fill value) where the text is not an integer."""
    v = ds.createVariable(name, "i4", (dim,), fill_value=-1)
    v[:] = np.array([-1 if (i := int_or_none(t)) is None else i for t in texts], dtype="i4")
    v.long_name = long_name
    return v


def qc_value(text):
    """A CSV flag character as a byte; blank (or anything that is not a digit) is the fill value -1."""
    text = (text or "").strip()
    return int(text) if len(text) == 1 and text.isdigit() else -1


def qc_variable(ds, name, texts, dim, long_name):
    v = ds.createVariable(name, "i1", (dim,), fill_value=-1)
    if len(texts):
        v[:] = np.array([qc_value(t) for t in texts], dtype="i1")
    v.long_name = long_name
    v.flag_values = np.arange(10, dtype="i1")
    v.flag_meanings = QC_FLAG_MEANINGS
    return v


def float_variable(ds, name, values, dim, units, long_name, std=None, vmin=None, vmax=None):
    v = ds.createVariable(name, "f8", (dim,), fill_value=math.nan)
    if len(values):
        v[:] = values
    set_var_attrs(v, units, long_name, std, vmin, vmax)
    return v


def time_variable(ds, name, values, dim, long_name, axis=None):
    v = ds.createVariable(name, "f8", (dim,), fill_value=math.nan)
    v[:] = values
    v.long_name, v.units, v.calendar = long_name, TIME_UNITS, "standard"
    if axis:
        v.standard_name, v.axis = "time", axis
    return v


def position_variables(ds, dim, lats, lons, what):
    for name, vals, std, units, axis in (("latitude", lats, "latitude", "degrees_north", "Y"), ("longitude", lons, "longitude", "degrees_east", "X")):
        v = float_variable(ds, name, vals, dim, units, f"{what} {name}", std)
        v.axis = axis


def sort_key(text):
    """Integers in numeric order (cycle 9 before cycle 10), anything else after them as text."""
    i = int_or_none(text)
    return (0, i, "") if i is not None else (1, 0, (text or "").strip())


def profile_key(r):
    return (r["platform_number"].strip(), r["cycle_number"].strip())


def ragged_groups(profile_rows, level_rows):
    """Profiles ordered by (time, platform, cycle) with their level rows, CSV order kept inside a profile.

    One profile row per (platform, cycle): the first. Of the level rows of a profile, exact repeats (the same in every
    column) are dropped, first kept: a lost state file makes the CSVs list a profile twice. Level rows whose profile has
    no row are left out; the count is returned with the groups."""
    first = {}
    for r in profile_rows:
        first.setdefault(profile_key(r), r)
    by, seen, orphans = {}, set(), 0
    for r in level_rows:
        k = profile_key(r)
        if k not in first:
            orphans += 1
            continue
        ident = (k, tuple(sorted(r.items())))
        if ident in seen:
            continue
        seen.add(ident)
        by.setdefault(k, []).append(r)
    profiles = sorted(first.values(), key=lambda r: (r["profile_time_utc"].strip(), sort_key(r["platform_number"]), sort_key(r["cycle_number"])))
    return [(p, by.get(profile_key(p), [])) for p in profiles], orphans


def build_profiles(path, voyage, family, profile_rows, level_rows, meta, malformed=0):
    """Argo profiles as a CF contiguous ragged array: dimension profile, and obs holding every level in profile order."""
    import netCDF4
    groups, orphans = ragged_groups(profile_rows, level_rows)
    profiles = [p for p, _ in groups]
    levels = [lv for _, lvs in groups for lv in lvs]
    specs = nc_specs.PROFILE_LEVEL_VARS[family]
    times = [to_seconds(p["profile_time_utc"]) for p in profiles]
    lats = [to_float(p["profile_latitude"]) for p in profiles]
    lons = [to_float(p["profile_longitude"]) for p in profiles]
    tmp = path + ".tmp"
    with netCDF4.Dataset(tmp, "w", format="NETCDF4") as ds:
        ds.createDimension("profile", len(profiles))
        ds.createDimension("obs", len(levels) or None)       # a size of 0 would mean unlimited to the library; None is the same and honest
        char_array(ds, "profile_id", [f"{k[0]}:{k[1]}" for k in map(profile_key, profiles)], "profile",
                   cf_role="profile_id", long_name="profile identifier, platform_number:cycle_number")
        time_variable(ds, "time", times, "profile", "time of the profile (UTC)", axis="T")
        position_variables(ds, "profile", lats, lons, "profile")
        rs = ds.createVariable("row_size", "i4", ("profile",))
        rs[:] = np.array([len(lvs) for _, lvs in groups], dtype="i4")
        rs.long_name, rs.sample_dimension = "number of levels in the profile", "obs"
        int_array(ds, "platform_number", [p["platform_number"] for p in profiles], "profile", "float WMO number")
        int_array(ds, "cycle_number", [p["cycle_number"] for p in profiles], "profile", "profile cycle number")
        for col, name, units, long_name in nc_specs.PROFILE_FLOAT_VARS:
            float_variable(ds, name, [to_float(p.get(col)) for p in profiles], "profile", units, long_name)
        for col, name, long_name in nc_specs.PROFILE_TIME_VARS:
            time_variable(ds, name, [to_seconds(p.get(col)) for p in profiles], "profile", long_name)
        for col, name, long_name in nc_specs.PROFILE_TEXT_VARS:
            if col in profiles[0]:
                char_array(ds, name, [p.get(col) for p in profiles], "profile", long_name=long_name)
        for col, name, dtype, units, long_name, std, vmin, vmax, qc in specs:       # the shallowest sample, from the profile row
            if col in profiles[0]:
                float_variable(ds, f"shallowest_{name}", [to_float(p.get(col)) for p in profiles], "profile", units, f"shallowest {long_name}", None, vmin, vmax)
                if qc and qc in profiles[0]:
                    qc_variable(ds, f"shallowest_{qc}", [p.get(qc) for p in profiles], "profile", f"quality flag of the shallowest {long_name}")
                    ds[f"shallowest_{name}"].ancillary_variables = f"shallowest_{qc}"
        for col, name, dtype, units, long_name, std, vmin, vmax, qc in specs:
            v = float_variable(ds, name, [to_float(lv.get(col)) for lv in levels], "obs", units, long_name, std, vmin, vmax)
            if name == "pres":
                v.axis, v.coordinates = "Z", "time latitude longitude"
            else:
                v.coordinates = "time latitude longitude pres"
            if qc:
                qc_variable(ds, qc, [lv.get(qc) for lv in levels], "obs", f"quality flag of {long_name} (Argo flag scale)")
                v.ancillary_variables = qc
        global_attributes(ds, meta, voyage, nc_specs.PROFILE_TITLES[family], times, lats, lons, "profile")
        set_comment(ds, f"{orphans} level rows had no profile row and were left out" if orphans else "", malformed_comment(malformed))
    os.replace(tmp, path)
    return path


def build_drifters(path, voyage, rows, meta, malformed=0):
    """Drifter observations as a CF contiguous ragged array: dimension trajectory (one per buoy), obs in buoy then time order."""
    import netCDF4
    seen, kept = set(), []
    for r in rows:                      # the same observation twice (a lost state file) counts once; a differing value is kept
        ident = tuple(r.get(c, "") for c in ("platform_code", "obs_time_utc", "latitude", "longitude", "observation_depth_m", "sst_degC", "slp_hPa"))
        if ident not in seen:
            seen.add(ident)
            kept.append(r)
    by = {}
    for r in kept:
        by.setdefault(r["platform_code"].strip(), []).append(r)
    codes = sorted(by)
    obs = []
    for c in codes:
        obs.extend(sorted(by[c], key=lambda r: to_seconds(r["obs_time_utc"])))       # sorted() is stable: ties keep CSV order
    times = [to_seconds(r["obs_time_utc"]) for r in obs]
    lats = [to_float(r["latitude"]) for r in obs]
    lons = [to_float(r["longitude"]) for r in obs]
    tmp = path + ".tmp"
    with netCDF4.Dataset(tmp, "w", format="NETCDF4") as ds:
        ds.createDimension("trajectory", len(codes))
        ds.createDimension("obs", len(obs))
        char_array(ds, "trajectory_id", codes, "trajectory", cf_role="trajectory_id", long_name="drifter platform code")
        char_array(ds, "country", [by[c][0].get("country") for c in codes], "trajectory", long_name="country of the drifter")
        rs = ds.createVariable("row_size", "i4", ("trajectory",))
        rs[:] = np.array([len(by[c]) for c in codes], dtype="i4")
        rs.long_name, rs.sample_dimension = "number of observations of the drifter", "obs"
        time_variable(ds, "time", times, "obs", "time of the observation (UTC)", axis="T")
        position_variables(ds, "obs", lats, lons, "drifter")
        for col, name, long_name in nc_specs.DRIFTER_TIME_VARS:
            time_variable(ds, name, [to_seconds(r.get(col)) for r in obs], "obs", long_name)
        for col, name, units, long_name, std, vmin, vmax in nc_specs.DRIFTER_VARS:
            v = float_variable(ds, name, [to_float(r.get(col)) for r in obs], "obs", units, long_name, std, vmin, vmax)
            if name in ("sst", "slp", "distance_from_ship_km", "observation_depth"):
                v.coordinates = "time latitude longitude"
        char_array(ds, "source", [r.get("source") for r in obs], "obs", long_name="data source")
        global_attributes(ds, meta, voyage, nc_specs.TITLE_DRIFTERS, times, lats, lons, "trajectory")
        set_comment(ds, malformed_comment(malformed))
    os.replace(tmp, path)
    return path


class Paths(list):
    """The files written; `.malformed` counts the CSV rows left out of them because they were cut off or had extra cells."""
    malformed = 0

    def __init__(self, *a):
        super().__init__(*a)
        self.by_product = {}


def build_other(folder, voyage, product, meta, outdir, tally=None):
    """Argo (core, biogeochemical) and drifters; None when there is no profile or buoy row yet. Skipped rows add to tally.malformed."""
    tally = Paths() if tally is None else tally
    if product in nc_specs.PROFILE_LEVEL_VARS:
        profile_rows = read_family(folder, product)
        tally.malformed += profile_rows.malformed
        if not profile_rows:
            return None
        level_rows = read_family(folder, product + "_levels")
        tally.malformed += level_rows.malformed
        os.makedirs(outdir, exist_ok=True)
        return build_profiles(os.path.join(outdir, f"{product}_{voyage}.nc"), voyage, product, profile_rows, level_rows, meta,
                              profile_rows.malformed + level_rows.malformed)
    if product == "drifters":
        rows = read_family(folder, product)
        tally.malformed += rows.malformed
        if not rows:
            return None
        os.makedirs(outdir, exist_ok=True)
        return build_drifters(os.path.join(outdir, f"drifters_{voyage}.nc"), voyage, rows, meta, rows.malformed)
    return None


def build_product(folder, voyage, product, meta, tally=None):
    """Build one product's NetCDF file from its CSVs; None when there are no rows yet. Skipped rows add to tally.malformed."""
    outdir = os.path.join(folder, "netcdf")
    if product not in nc_specs.TRAJECTORY_SPECS:
        return build_other(folder, voyage, product, meta, outdir, tally)
    rows = read_family(folder, product)
    if tally is not None:
        tally.malformed += rows.malformed
    if not rows:
        return None
    os.makedirs(outdir, exist_ok=True)
    return build_trajectory(os.path.join(outdir, f"{product}_{voyage}.nc"), voyage, product, rows, meta, rows.malformed)


def _folder(cfg, voyage):
    return os.path.join(cfg.output["root"], voyage, cfg.output["folder"])


def build_all(cfg, voyage, names, now):
    """Build the file of every named product that has CSV rows; the paths written (`.malformed`: CSV rows left out)."""
    folder = _folder(cfg, voyage)
    paths = Paths()
    for name in names:
        before = paths.malformed
        path = build_product(folder, voyage, name, cfg.metadata, paths)
        if paths.malformed > before:
            paths.by_product[name] = paths.malformed - before
        if path:
            paths.append(path)
    return paths


BAD_QC_FLAGS = (3, 4)      # Argo: probably bad, bad. Such values may be physically impossible; they are not a finding.


def warn_out_of_range(path):
    """Messages, one per variable, for values outside the variable's valid_min/valid_max; [] when there are none.

    Reads the file raw (auto-masking off: otherwise the library hides every value outside the range and the check finds
    nothing). NaN and fill are never out of range. A value whose quality companion (ancillary_variables) holds 3 or 4 is
    skipped. The file is only read."""
    import netCDF4
    found = []
    with netCDF4.Dataset(path) as ds:
        ds.set_auto_mask(False)
        for name, v in ds.variables.items():
            if "valid_min" not in v.ncattrs() or "valid_max" not in v.ncattrs():
                continue
            vmin, vmax = float(v.valid_min), float(v.valid_max)
            values = np.asarray(v[:], dtype="f8")
            outside = np.isfinite(values) & ((values < vmin) | (values > vmax))
            for qc_name in getattr(v, "ancillary_variables", "").split():
                if qc_name in ds.variables:
                    outside &= ~np.isin(np.asarray(ds.variables[qc_name][:]), BAD_QC_FLAGS)
            if outside.any():
                found.append(f"{name}: {int(outside.sum())} value(s) outside [{vmin}, {vmax}]")
    return found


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
    else:
        print(f"free-underway-data {voyage}: wrote {len(paths)} NetCDF file(s)")
    for p in paths:
        print(f"  {p}")
        for message in warn_out_of_range(p):
            print(f"warning: {os.path.basename(p)}: {message}")
    for product, n in paths.by_product.items():
        print(f"warning: {product}: {n} malformed CSV row(s) skipped")
    return 0


def build_after_run(cfg, voyage, names, now):
    """Called after a run: never raises; 'ok: N file(s)' or 'error: why'."""
    try:
        paths = build_all(cfg, voyage, names, now)
        flagged = sum(len(warn_out_of_range(p)) for p in paths)
        return (f"ok: {len(paths)} file(s)" + (f"; warning: {flagged} variable(s) have values outside their valid range" if flagged else "")
                + (f"; warning: {paths.malformed} malformed CSV row(s) skipped" if paths.malformed else ""))
    except ImportError:
        return "error: free_underway_data[netcdf] needs the netCDF4 package (pip install free_underway_data[netcdf])"
    except Exception as e:
        return f"error: {type(e).__name__}: {e}"
