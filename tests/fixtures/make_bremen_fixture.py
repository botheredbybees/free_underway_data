"""Writes tests/fixtures/arctic_small.tif: a 40 x 40 stand-in for a Bremen Arctic daily file.

It carries the same GeoTIFF tags the real Arctic file carries (palette image, scale, tiepoint, geokeys
for EPSG:3413 and its text), but covers only a patch of the Arctic Ocean near 82 N, 0 E:

    rows 0-7, cols 0-7   land code (120)
    cols 0-23            open water (0)
    col 24               thin ice below the edge threshold (14)
    cols 25-27           marginal ice (40)
    cols 28-39           pack ice (100)

Run:  python tests/fixtures/make_bremen_fixture.py
"""
import os

import numpy as np
from PIL import Image
from PIL.TiffImagePlugin import ImageFileDirectory_v2

NROW = NCOL = 40
CELL = 3125.0
X0, Y0 = 550000.0, -550000.0          # EPSG:3413 metres of the top-left corner (the real file's is -3850000, 5850000)
LAND, OPEN, THIN, MARGINAL, PACK = 120, 0, 14, 40, 100

GEOKEYS = (1, 1, 0, 8, 1024, 0, 1, 32767, 1025, 0, 1, 1, 1026, 34737, 49, 0, 2049, 34737, 7, 49, 2054, 0, 1, 9102,
           3072, 0, 1, 3413, 3073, 34737, 416, 56, 3076, 0, 1, 9001)
GEOASCII = ('WGS 84 / NSIDC Sea Ice Polar Stereographic North|WGS 84|ESRI PE String = PROJCS["WGS_1984_NSIDC_Sea_Ice_'
            'Polar_Stereographic_North",GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",SPHEROID["WGS_1984",6378137.0,'
            '298.257223563]],PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]],PROJECTION["Stereographic_'
            'North_Pole"],PARAMETER["False_Easting",0.0],PARAMETER["False_Northing",0.0],PARAMETER["Central_'
            'Meridian",-45.0],PARAMETER["Standard_Parallel_1",70.0],UNIT["Meter",1.0]]|')


def make_array():
    g = np.full((NROW, NCOL), OPEN, dtype="uint8")
    g[:, 24] = THIN
    g[:, 25:28] = MARGINAL
    g[:, 28:] = PACK
    g[0:8, 0:8] = LAND
    return g


def write(path):
    im = Image.fromarray(make_array(), mode="P")
    palette = [0, 0, 0] * 256            # the real file has a colour table; its colours do not matter here
    im.putpalette(palette)
    tags = ImageFileDirectory_v2()
    tags[270] = "AMSR2 sea ice concentration using the ASI algorithm."
    tags[33550] = (CELL, CELL, 0.0)
    tags[33922] = (0.0, 0.0, 0.0, X0, Y0, 0.0)
    tags[34735] = GEOKEYS
    tags[34737] = GEOASCII
    im.save(path, format="TIFF", compression="tiff_adobe_deflate", tiffinfo=tags)


if __name__ == "__main__":
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "arctic_small.tif")
    write(out)
    print(out, os.path.getsize(out), "bytes")
