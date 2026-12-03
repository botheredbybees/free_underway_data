"""Shared pieces of the golden test and of record.py: the legacy loader, a recorded-response Net, the synthetic Bremen grid,
the fake Copernicus datasets and the one-row position file.

Deliberately imports nothing from free_underway_data at module level except where a function needs it, so record.py can use it
with only the legacy script."""
import datetime as dt
import functools
import hashlib
import importlib.util
import json
import re
import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
RESPONSES = HERE / "responses"
VOYAGE = "GOLD01"
POSITION_FILE = "underwaymerger/uwy_data_1min_resolution.csv"       # the relative path the legacy script reads its position from
# The legacy and the package read these module globals at call time; setting both keeps the recorded data small.
MAX_NEW_ARGO, MAX_NEW_ARGO_BGC = 3, 2
# One order for both implementations (the InfluxDB line list is compared in order).
PRODUCT_ORDER = ["sea_ice", "sst_mur", "chlorophyll_noaa20", "argo", "argo_bgc", "drifters",
                 "sst_ostia", "chlorophyll_copernicus", "currents_sea_level", "waves"]
POSITION_CONFIG = {"source": "csv", "path": "{voyage_dir}/" + POSITION_FILE,
                   "columns": {"time": "_time", "latitude": "latitude-[deg]", "longitude": "longitude-[deg]"},
                   "time_format": "%Y-%m-%d %H:%M", "max_age_hours": 3.0}


@functools.lru_cache(maxsize=None)
def load_legacy(legacy_dir):
    """The legacy script as a module. Its directory is on sys.path only while it loads (it imports two sibling modules)."""
    sys.path.insert(0, str(legacy_dir))
    no_pyc, sys.dont_write_bytecode = sys.dont_write_bytecode, True       # the legacy directory is read-only to us
    try:
        spec = importlib.util.spec_from_file_location("legacy_sat", Path(legacy_dir) / "satellite_and_argo_sidecars.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        sys.path.remove(str(legacy_dir))
        sys.dont_write_bytecode = no_pyc
    return mod


def parse_now(text):
    return dt.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)


def url_file(url):
    return hashlib.sha1(url.encode()).hexdigest() + ".txt"


# --- recorded responses ------------------------------------------------------------------------------------------------

class Response:
    def __init__(self, text):
        self.text, self.content, self.status_code = text, text.encode("utf-8"), 200


# The VIIRS chlorophyll dataset moved (recorded answers came through the old address's 302): the legacy script still asks the old
# address, the package asks the new one. The server returns the same data, so the recorded answer of the old URL serves both.
OLD_CHL = "https://coastwatch.pfeg.noaa.gov/erddap/griddap/nesdisVHNnoaa20chlaDaily.csv?"
NEW_CHL = "https://coastwatch.noaa.gov/erddap/griddap/noaacwN20VIIRSchlaDaily.csv?"
OLD_CHL_SOURCE = "NOAA CoastWatch ERDDAP nesdisVHNnoaa20chlaDaily (VIIRS NOAA-20 NRT)"
NEW_CHL_SOURCE = "NOAA CoastWatch ERDDAP noaacwN20VIIRSchlaDaily (VIIRS NOAA-20 NRT)"
CHL_DIR = "noaa_coastwatch/chlorophyll_noaa20/"


def legacy_url(url):
    """The recorded (old-address) form of a URL: only the chlorophyll address differs."""
    return OLD_CHL + url[len(NEW_CHL):] if url.startswith(NEW_CHL) else url


def legacy_chlorophyll_tree(tree):
    """{path: bytes} with the `source` column (the last one) of the chlorophyll_noaa20 rows in the legacy wording. Nothing else changes."""
    out = {}
    for path, blob in tree.items():
        if path.startswith(CHL_DIR):
            lines = blob.decode().split("\n")
            blob = "\n".join(l[:-len(NEW_CHL_SOURCE)] + OLD_CHL_SOURCE if l.endswith(NEW_CHL_SOURCE) else l for l in lines).encode()
        out[path] = blob
    return out


def legacy_chlorophyll_lines(lines):
    """InfluxDB lines with the `dataset` tag of the chlorophyll_noaa20 points in the legacy wording. Nothing else changes."""
    return [l.replace(",dataset=noaacwN20VIIRSchlaDaily", ",dataset=nesdisVHNnoaa20chlaDaily", 1)
            if l.startswith("chlorophyll_noaa20,") else l for l in lines]


LAG_FIELD = re.compile(r",lag_from_ship_hours=[-0-9.e]+")


def legacy_lines(lines):
    """InfluxDB lines in the legacy form: the chlorophyll dataset name (above) and without `lag_from_ship_hours`, the one field the
    package adds to the Argo, Argo BGC and drifter points. Nothing else changes."""
    return [LAG_FIELD.sub("", l, count=1) for l in legacy_chlorophyll_lines(lines)]


class RecordedNet:
    """A Net stand-in answering from responses/index.json. error_cls is the ProductError of the implementation under test
    (the legacy script and the package each have their own). An unrecorded URL is an error, never a silent empty answer."""

    def __init__(self, error_cls, directory=RESPONSES):
        self.dir = Path(directory)
        self.index = json.loads((self.dir / "index.json").read_text())
        self.error_cls = error_cls
        self.bytes = 0
        self.requested = []
        self.redirects = []

    def get(self, url):
        self.requested.append(url)
        entry = self.index.get(legacy_url(url))
        if entry is None:
            raise self.error_cls(f"no recorded response for {url}")
        if "error" in entry:
            raise self.error_cls(entry["error"])
        with open(self.dir / entry["file"], newline="", encoding="utf-8") as f:
            return Response(f.read())


# --- ship position -----------------------------------------------------------------------------------------------------

def write_position_csv(voyage_dir, now, lat, lon):
    """The one-row position CSV both implementations read: a few minutes before `now`, with a decoy latitude column."""
    path = Path(voyage_dir) / POSITION_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    when = (now - dt.timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M")
    path.write_text(f"_time,latitude_1-[x],latitude-[deg],longitude-[deg],other\n{when},99,{lat},{lon},x\n")
    return path


# --- Bremen: a synthetic Antarctic grid (the Bremen file is not recorded) ---------------------------------------------------

BREMEN_CELL = 3125.0
MARGIN = 60        # cells of grid kept around the ship positions


def _xy(positions):
    from pyproj import Transformer
    to_xy = Transformer.from_crs("EPSG:4326", "EPSG:3976", always_xy=True)
    return [to_xy.transform(lon, lat) for lat, lon in positions]


def _bremen_grid(positions):
    """(array, x0, y0): a polar-stereographic grid in the real file's layout (3.125 km cells, EPSG:3976) that covers every ship
    position (the real grid stops at about 55 S, so a ship further north would be outside it), holding open water and, around each
    position, noisy ice that thins to the west (so the ship cell, its 3x3 mean and the distance to the ice edge are all
    non-trivial) and a land block."""
    xy = _xy(positions)
    cols_of = [(x - min(p[0] for p in xy)) / BREMEN_CELL for x, _ in xy]
    x0 = min(p[0] for p in xy) - MARGIN * BREMEN_CELL
    y0 = max(p[1] for p in xy) + MARGIN * BREMEN_CELL
    ncol = int(max(cols_of)) + 2 * MARGIN + 1
    nrow = int((max(p[1] for p in xy) - min(p[1] for p in xy)) / BREMEN_CELL) + 2 * MARGIN + 1
    g = np.zeros((nrow, ncol), dtype="uint8")
    rng = np.random.default_rng(20261129)
    for x, y in xy:
        r, c = int(math.floor((y0 - y) / BREMEN_CELL)), int(math.floor((x - x0) / BREMEN_CELL))
        rows, cols = np.mgrid[r - 40:r + 41, c - 40:c + 41]
        noise = rng.integers(-10, 11, size=rows.shape)
        g[r - 40:r + 41, c - 40:c + 41] = np.clip(43 + (cols - c) * 4 + noise, 0, 100)
        g[r - 30:r - 20, c + 10:c + 20] = 120
        g[r, c] = 43
    return g, x0, y0


@functools.lru_cache(maxsize=None)
def _bremen_bytes(positions):
    import io
    from PIL import Image
    from PIL.TiffImagePlugin import ImageFileDirectory_v2
    grid, x0, y0 = _bremen_grid(positions)
    tags = ImageFileDirectory_v2()
    tags[33550] = (BREMEN_CELL, BREMEN_CELL, 0.0)
    tags[33922] = (0.0, 0.0, 0.0, x0, y0, 0.0)
    buf = io.BytesIO()
    Image.fromarray(grid).save(buf, format="TIFF", compression="tiff_adobe_deflate", tiffinfo=tags)
    return buf.getvalue()


def write_bremen(cache_dir, now, positions):
    """Put the synthetic grid in cache_dir under the name of the day before `now` (the code looks back from yesterday)."""
    day = (now - dt.timedelta(days=1)).date()
    name = f"asi-AMSR2-s3125-{day.strftime('%Y%m%d')}-v5.4.tif"
    Path(cache_dir).mkdir(parents=True, exist_ok=True)
    path = Path(cache_dir) / name
    path.write_bytes(_bremen_bytes(tuple(tuple(p) for p in positions)))
    return path


# --- Copernicus: the same fake dataset for both implementations ------------------------------------------------------------

def fake_dataset(values, units=None, times=("2026-11-25", "2026-11-26", "2026-11-27")):
    """values: {var: [per time]} on a 2x2 grid, same value in every cell (as in the legacy tests)."""
    import xarray as xr
    t = np.array(times, dtype="datetime64[ns]")
    data = {}
    for v, series in values.items():
        arr = np.array(series, dtype=float)[:, None, None] * np.ones((len(times), 2, 2))
        data[v] = (("time", "latitude", "longitude"), arr, {"units": (units or {}).get(v, "")})
    return xr.Dataset(data, coords={"time": t, "latitude": [-45.1, -45.0], "longitude": [149.9, 150.0]})


def copernicus_datasets(legacy, now):
    """{dataset id: dataset}: every one has values, the CHL series ends in NaN (the latest valid time is used), OSTIA is in Kelvin."""
    days = tuple((now - dt.timedelta(days=d)).strftime("%Y-%m-%d") for d in (3, 2, 1))
    return {
        legacy.CURRENTS_DATASET: fake_dataset({"adt": [0.4, 0.41, 0.47], "sla": [0.0, 0.01, -0.003],
                                               "ugos": [0.0, 0.05, 0.1], "vgos": [0.0, 0.07, 0.13]}, times=days),
        legacy.WAVES_DATASET: fake_dataset({"VHM0": [1.0, 1.1, 1.234], "VMDR": [150.0, 152.0, 158.51]}, times=days),
        legacy.CHL_CMEMS_DATASET: fake_dataset({"CHL": [0.5, 0.6112, np.nan]}, times=days),
        legacy.SST_OSTIA_DATASET: fake_dataset({"analysed_sst": [288.0, 288.5, 288.65], "sea_ice_fraction": [0.0, 0.0, 0.12]},
                                               units={"analysed_sst": "kelvin"}, times=days),
    }


def cmems_open_for(datasets):
    """A `cmems_open` replacement: the dataset for the ID, whatever else is asked (an unknown ID is a KeyError, so a product
    that asks for another dataset than the legacy one fails loudly)."""
    def cmems_open(dataset_id, variables, lat, lon, now, days=6, hours=None, box=0.3):
        return datasets[dataset_id]
    return cmems_open


def patch_both(mp, legacy, package_argo, package_copernicus, now):
    """The patches the golden run needs, on both implementations (module globals, read at call time)."""
    mp.setattr(legacy, "ARGO_MAX_NEW_PER_RUN", MAX_NEW_ARGO)
    mp.setattr(legacy, "ARGO_BGC_MAX_NEW_PER_RUN", MAX_NEW_ARGO_BGC)
    mp.setattr(package_argo, "ARGO_MAX_NEW_PER_RUN", MAX_NEW_ARGO)
    mp.setattr(package_argo, "ARGO_BGC_MAX_NEW_PER_RUN", MAX_NEW_ARGO_BGC)
    fn = cmems_open_for(copernicus_datasets(legacy, now))
    mp.setattr(legacy, "cmems_open", fn)
    mp.setattr(package_copernicus, "cmems_open", fn)
