import datetime as dt
import math
import os
import sys
from pathlib import Path

import numpy as np
import pytest

from free_underway_data.sources import bremen
from free_underway_data.sources.bremen import BREMEN_LAND, sea_ice_from_grid

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
import make_bremen_fixture as fx  # noqa: E402

CELL = 3125.0
X0, Y0 = -3950000.0, 4350000.0


def make_grid():
    """2656 x 2528 Bremen-shaped grid: open water, a 100 % ice block, one land block."""
    g = np.zeros((2656, 2528), dtype='uint8')
    return g


def cell_of(lat, lon):
    from pyproj import Transformer
    x, y = Transformer.from_crs('EPSG:4326', 'EPSG:3976', always_xy=True).transform(lon, lat)
    return int(math.floor((Y0 - y) / CELL)), int(math.floor((x - X0) / CELL))


def test_sea_ice_open_water_distance_is_to_the_nearest_ice_cell():
    g = make_grid()
    r, c = cell_of(-60.0, 0.0)
    g[r - 40:r + 40, c + 20:c + 60] = 100                # ice a little east of the ship
    conc, mean3, dist = sea_ice_from_grid(g, X0, Y0, CELL, -60.0, 0.0)
    assert conc == 0.0 and mean3 == 0.0
    assert dist is not None and 50 < dist < 150           # 20 cells x 3.125 km = 62 km


def test_sea_ice_inside_ice_distance_is_negative_to_open_water():
    g = make_grid()
    r, c = cell_of(-62.0, 10.0)
    g[r - 30:r + 30, c - 30:c + 30] = 100
    conc, mean3, dist = sea_ice_from_grid(g, X0, Y0, CELL, -62.0, 10.0)
    assert conc == 100.0 and mean3 == 100.0
    assert dist is not None and dist < 0 and 50 < abs(dist) < 130


def test_sea_ice_ship_outside_the_grid_has_no_concentration_but_a_distance():
    g = make_grid()
    r, c = cell_of(-70.0, 0.0)
    g[r - 5:r + 5, c - 5:c + 5] = 80
    conc, mean3, dist = sea_ice_from_grid(g, X0, Y0, CELL, -43.0, 147.0)
    assert conc is None and mean3 is None
    assert dist is not None and dist > 1000


def test_sea_ice_land_cell_is_not_a_concentration():
    g = make_grid()
    r, c = cell_of(-65.0, 20.0)
    g[r - 3:r + 3, c - 3:c + 3] = BREMEN_LAND
    g[r - 3:r + 3, c + 10:c + 14] = 100
    conc, _, dist = sea_ice_from_grid(g, X0, Y0, CELL, -65.0, 20.0)
    assert conc is None and dist is not None and dist > 0


def test_sea_ice_below_the_edge_threshold_counts_as_open_water():
    g = make_grid()
    r, c = cell_of(-60.0, 0.0)
    g[r - 5:r + 5, c - 5:c + 5] = 14                      # thin ice below 15 %: open water for the edge
    g[r - 5:r + 5, c + 30:c + 40] = 15
    conc, _, dist = sea_ice_from_grid(g, X0, Y0, CELL, -60.0, 0.0)
    assert conc == 14.0 and dist > 0


# --- hemispheres ---------------------------------------------------------------------------------------------------

NOW = dt.datetime(2026, 11, 27, 19, 45, tzinfo=dt.timezone.utc)
FIXTURE = Path(__file__).parent / "fixtures" / "arctic_small.tif"
ARCTIC = "EPSG:3413"                      # NSIDC polar stereographic north: what the real file declares (see bremen.py)
ANTARCTIC_SOURCE = "Bremen AMSR2 3.125 km v5.4"


class TifNet:
    """Answers any Bremen URL with the given bytes and remembers what was asked."""

    def __init__(self, payload=b"II*\x00"):
        self.urls, self.payload = [], payload

    def get(self, url):
        self.urls.append(url)

        class R:
            content = self.payload
        return R()


def fixture_cell_latlon(row, col):
    """Latitude and longitude of the centre of a fixture cell, from the fixture's own constants."""
    from pyproj import Transformer
    x = fx.X0 + (col + 0.5) * fx.CELL
    y = fx.Y0 - (row + 0.5) * fx.CELL
    lon, lat = Transformer.from_crs(ARCTIC, "EPSG:4326", always_xy=True).transform(x, y)
    return lat, lon


def geodesic_km(a, b):
    from pyproj import Geod
    return Geod(ellps="WGS84").inv(a[1], a[0], b[1], b[0])[2] / 1000.0


def fixture_grid():
    return bremen.read_bremen_tif(str(FIXTURE))


def test_urls_name_the_right_grid_and_file():
    a, n = bremen.HEMISPHERES["antarctic"], bremen.HEMISPHERES["arctic"]
    assert "s3125" in a["url"] and "Antarctic3125" in a["url"]
    assert "n3125" in n["url"] and "Arctic3125" in n["url"]
    assert a["crs"] == "EPSG:3976" and n["crs"] == "EPSG:3413"
    assert a["source"] == ANTARCTIC_SOURCE and n["source"] == ANTARCTIC_SOURCE + " (Arctic grid)"


def test_the_fixture_reads_with_the_arctic_tag_layout():
    grid, x0, y0, cell = fixture_grid()
    assert grid.shape == (fx.NROW, fx.NCOL) and (x0, y0, cell) == (fx.X0, fx.Y0, fx.CELL)
    assert FIXTURE.stat().st_size < 20 * 1024


def test_both_picks_the_hemisphere_from_the_ships_latitude(tmp_path, monkeypatch):
    chosen = []

    def fake(now, net, cache, hemisphere="antarctic"):
        chosen.append(hemisphere)
        raise bremen.ProductError("stop")

    monkeypatch.setattr(bremen, "find_bremen_file", fake)
    for lat, expected in ((-60.0, "antarctic"), (72.0, "arctic")):
        with pytest.raises(bremen.ProductError):
            bremen.fetch_sea_ice(NOW, (NOW, lat, 10.0), None, cache_dir=str(tmp_path), options={"hemisphere": "both"})
        assert chosen[-1] == expected


def test_no_option_means_the_antarctic_file_as_before(tmp_path):
    net = TifNet()
    with pytest.raises(Exception):
        bremen.fetch_sea_ice(NOW, (NOW, -60.0, 10.0), net, cache_dir=str(tmp_path))
    assert "Antarctic3125/asi-AMSR2-s3125-20261126-v5.4.tif" in net.urls[0]


def test_arctic_fetch_asks_for_the_arctic_file_and_reads_it(tmp_path):
    net = TifNet(FIXTURE.read_bytes())
    lat, lon = fixture_cell_latlon(20, 30)
    tables = bremen.fetch_sea_ice(NOW, (NOW, lat, lon), net, cache_dir=str(tmp_path), options={"hemisphere": "arctic"})
    assert net.urls == ["https://data.seaice.uni-bremen.de/amsr2/asi_daygrid_swath/n3125/2026/nov/Arctic3125/"
                        "asi-AMSR2-n3125-20261126-v5.4.tif"]
    assert (tmp_path / "asi-AMSR2-n3125-20261126-v5.4.tif").exists()
    name, columns, row = tables[0]
    assert name == "sea_ice" and columns == bremen.SEA_ICE_COLUMNS
    assert row["sea_ice_concentration_pct"] == "100" and row["product_valid_date"] == "2026-11-26"


def test_find_file_steps_back_a_day_when_the_arctic_file_is_missing(tmp_path):
    class Net:
        def __init__(self):
            self.urls = []

        def get(self, url):
            self.urls.append(url)
            if len(self.urls) == 1:
                raise bremen.ProductError("404")
            return TifNet().get(url)

    net = Net()
    path, day = bremen.find_bremen_file(NOW, net, str(tmp_path), hemisphere="arctic")
    assert day == dt.date(2026, 11, 25) and path.endswith("asi-AMSR2-n3125-20261125-v5.4.tif")
    assert "20261126" in net.urls[0] and "20261125" in net.urls[1]


def test_arctic_concentration_is_read_from_the_cell_the_arctic_projection_gives():
    grid, x0, y0, cell = fixture_grid()
    for (row, col), (conc, mean3) in {(20, 30): (100.0, 100.0), (20, 26): (40.0, 40.0), (20, 24): (14.0, 18.0),
                                      (20, 10): (0.0, 0.0)}.items():
        lat, lon = fixture_cell_latlon(row, col)
        got = bremen.sea_ice_from_grid(grid, x0, y0, cell, lat, lon, crs=ARCTIC)
        assert (got[0], got[1]) == (conc, mean3), (row, col)


def test_arctic_land_cell_is_not_a_concentration():
    grid, x0, y0, cell = fixture_grid()
    lat, lon = fixture_cell_latlon(3, 3)
    conc, mean3, dist = bremen.sea_ice_from_grid(grid, x0, y0, cell, lat, lon, crs=ARCTIC)
    assert conc is None and mean3 is None and dist is not None and dist > 0


def test_arctic_distance_uses_the_arctic_projection():
    grid, x0, y0, cell = fixture_grid()
    # ship at the centre of an open-water cell; the nearest ice (>= 15 %) is col 24's neighbour, col 25
    lat, lon = fixture_cell_latlon(20, 10)
    _, _, dist = bremen.sea_ice_from_grid(grid, x0, y0, cell, lat, lon, crs=ARCTIC)
    expected = geodesic_km((lat, lon), fixture_cell_latlon(20, 25))
    assert 47.0 < expected < 49.5                          # 15 cells x 3.125 km = 46.9 km on the map, a little more on the ground
    assert dist == pytest.approx(expected, abs=0.6)
    # inside the pack the distance is negative, to the thin-ice cell in col 24 (open water for the edge)
    lat, lon = fixture_cell_latlon(20, 35)
    conc, _, dist = bremen.sea_ice_from_grid(grid, x0, y0, cell, lat, lon, crs=ARCTIC)
    expected = geodesic_km((lat, lon), fixture_cell_latlon(20, 24))
    assert conc == 100.0 and dist == pytest.approx(-expected, abs=0.6)


def test_the_antarctic_projection_cannot_read_the_arctic_grid():
    grid, x0, y0, cell = fixture_grid()
    lat, lon = fixture_cell_latlon(20, 30)
    conc, mean3, _ = bremen.sea_ice_from_grid(grid, x0, y0, cell, lat, lon)   # default crs is the Antarctic one
    assert conc is None and mean3 is None


def test_source_names_the_grid(tmp_path, monkeypatch):
    lat, lon = fixture_cell_latlon(20, 30)
    day = dt.date(2026, 11, 26)
    monkeypatch.setattr(bremen, "find_bremen_file", lambda now, net, cache, hemisphere="antarctic": (str(FIXTURE), day))
    monkeypatch.setattr(bremen, "prune_cache", lambda *a, **k: None)
    arctic = bremen.fetch_sea_ice(NOW, (NOW, lat, lon), None, cache_dir=str(tmp_path), options={"hemisphere": "arctic"})
    assert arctic[0][2]["source"].endswith("(Arctic grid)")
    assert arctic[0][2]["source"] == "Bremen AMSR2 3.125 km v5.4 (Arctic grid)"
    both = bremen.fetch_sea_ice(NOW, (NOW, lat, lon), None, cache_dir=str(tmp_path), options={"hemisphere": "both"})
    assert both[0][2]["source"] == "Bremen AMSR2 3.125 km v5.4 (Arctic grid)"
    south = bremen.fetch_sea_ice(NOW, (NOW, -60.0, 10.0), None, cache_dir=str(tmp_path), options={"hemisphere": "antarctic"})
    assert south[0][2]["source"] == ANTARCTIC_SOURCE


@pytest.mark.network
def test_real_arctic_file_gives_a_number_at_85_north(tmp_path):
    from free_underway_data.net import Net
    now = dt.datetime.now(dt.timezone.utc)
    path, day = bremen.find_bremen_file(now, Net(), str(tmp_path), hemisphere="arctic")
    grid, x0, y0, cell = bremen.read_bremen_tif(path)
    conc, mean3, dist = bremen.sea_ice_from_grid(grid, x0, y0, cell, 85.0, 0.0, crs=ARCTIC)
    assert (now.date() - day).days <= bremen.BREMEN_MAX_LAG_DAYS
    assert isinstance(conc, float) and 0.0 <= conc <= 100.0
    assert isinstance(dist, float)


def test_the_cache_cleaner_deletes_only_old_sea_ice_downloads_and_leaves_other_files_alone(tmp_path):
    import os
    now = dt.datetime(2026, 11, 29, 12, 0, tzinfo=dt.timezone.utc)
    old = now.timestamp() - 30 * 86400
    names = {'asi-AMSR2-s3125-20261101-v5.4.tif': True, 'asi-AMSR2-n3125-20261101-v5.4.tif': True,
             'asi-AMSR2-s3125-20261102-v5.4.tif.part': True, 'important_notes.txt': False, 'aaa_old.dat': False,
             'asi-AMSR2-s3125-20261101-v5.4.tif.bak': False, 'my-asi-AMSR2-s3125.tif': False, 'asi-AMSR2-.csv': False}
    for name in names:
        (tmp_path / name).write_text('x')
        os.utime(tmp_path / name, (old, old))
    (tmp_path / 'asi-AMSR2-s3125-20261128-v5.4.tif').write_text('new')            # recent: kept
    (tmp_path / 'subdir').mkdir()
    os.utime(tmp_path / 'subdir', (old, old))
    bremen.prune_cache(str(tmp_path), now)
    left = {p.name for p in tmp_path.iterdir()}
    assert left == {n for n, ours in names.items() if not ours} | {'asi-AMSR2-s3125-20261128-v5.4.tif', 'subdir'}


def test_with_both_the_equator_itself_selects_the_arctic_grid(tmp_path, monkeypatch):
    chosen = []

    def fake(now, net, cache, hemisphere="antarctic"):
        chosen.append(hemisphere)
        raise bremen.ProductError("stop")

    monkeypatch.setattr(bremen, "find_bremen_file", fake)
    for lat in (-0.001, 0.0, 0.001):
        with pytest.raises(bremen.ProductError):
            bremen.fetch_sea_ice(NOW, (NOW, lat, 10.0), None, cache_dir=str(tmp_path), options={"hemisphere": "both"})
    assert chosen == ["antarctic", "arctic", "arctic"]


# --- a download that is not a TIFF is never cached (final review M6) ----------------------------------------------------------

HTML = b"<!doctype html><html><body>Please log in to the ship's network</body></html>"


@pytest.mark.parametrize("signature", [b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+"])      # classic and BigTIFF, both byte orders
def test_both_tiff_byte_orders_are_cached(tmp_path, signature):
    path, _ = bremen.find_bremen_file(NOW, TifNet(signature + b"rest"), str(tmp_path))
    assert open(path, "rb").read(4) == signature


def test_an_html_answer_is_not_cached_and_leaves_no_part_file(tmp_path):
    net = TifNet(HTML)
    with pytest.raises(bremen.ProductError, match="not a TIFF"):
        bremen.find_bremen_file(NOW, net, str(tmp_path))
    assert os.listdir(tmp_path) == []                              # no .tif, no .part
    assert len(net.urls) == bremen.BREMEN_MAX_LAG_DAYS             # every day was tried, none cached


def test_an_html_answer_for_one_day_is_skipped_like_a_missing_day(tmp_path):
    class Net:
        urls = []

        def get(self, url):
            self.urls.append(url)
            return TifNet(HTML if len(self.urls) == 1 else b"II*\x00rest").get(url)

    path, day = bremen.find_bremen_file(NOW, Net(), str(tmp_path))
    assert day == dt.date(2026, 11, 25) and open(path, "rb").read(4) == b"II*\x00"
    assert sorted(os.listdir(tmp_path)) == [os.path.basename(path)]


def test_a_bad_file_cached_by_an_earlier_version_is_replaced(tmp_path):
    bad = tmp_path / "asi-AMSR2-s3125-20261126-v5.4.tif"
    bad.write_bytes(HTML)
    path, day = bremen.find_bremen_file(NOW, TifNet(b"II*\x00rest"), str(tmp_path))
    assert day == dt.date(2026, 11, 26) and open(path, "rb").read(4) == b"II*\x00"
