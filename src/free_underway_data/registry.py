import textwrap

from .sources import argo, bremen, coastwatch, copernicus, osmc
from .config import PRODUCT_NAMES

# Where each product's CSVs go: one folder per data source, a folder per product inside it, and the file-name prefix.
# The two Argo families share the argo folder.
FILES = {
    'sea_ice': ('bremen_amsr2/sea_ice', 'sea_ice'),
    'sst_mur': ('noaa_coastwatch/sst_mur', 'sst_mur'),
    'chlorophyll_noaa20': ('noaa_coastwatch/chlorophyll_noaa20', 'chlorophyll_noaa20'),
    'sst_ostia': ('copernicus_marine/sst_ostia', 'sst_ostia'),
    'chlorophyll_copernicus': ('copernicus_marine/chlorophyll_copernicus', 'chlorophyll_copernicus'),
    'currents_sea_level': ('copernicus_marine/currents_sea_level', 'currents_sea_level'),
    'waves': ('copernicus_marine/waves', 'waves'),
    'argo': ('argo', 'argo_profiles_nearby'),
    'argo_bgc': ('argo', 'argo_bgc_profiles_nearby'),
    'argo_levels': ('argo', 'argo_profile_levels_nearby'),
    'argo_bgc_levels': ('argo', 'argo_bgc_profile_levels_nearby'),
    'drifters': ('noaa_osmc/drifters', 'drifters_nearby'),
}


# The products with one field per day, which `history --valid-on-day` takes from the sample's own UTC day. The others (waves, Argo,
# drifters) are sampled as they were at the sample time, as without the flag.
DAILY_PRODUCTS = ('sea_ice', 'sst_mur', 'chlorophyll_noaa20', 'sst_ostia', 'chlorophyll_copernicus', 'currents_sea_level')


README_HEAD = """Satellite, model and Argo context at the ship's position

Written by free_underway_data. One folder per data source, a folder per product
inside it, one CSV per UTC day. These are NOT ship measurements: each row is a satellite, model or Argo value sampled at the
ship's position when the job ran. Every row gives the product's valid time and its age in days, and the source.

Empty field = no value (cloud, ice, no pass, product not yet published). Nothing is interpolated or held forward.
Times are UTC. Positions are decimal degrees (WGS84), east and north positive.

"""

DOCS = {
    'sea_ice': """  bremen_amsr2/sea_ice/                        Bremen AMSR2 sea ice concentration (3.125 km, daily), at the ship cell
                           and a 3x3 cell mean, and the distance to the ice edge (nearest cell of at least 15 %
                           concentration; negative inside the ice, where it is the distance to the nearest open-water
                           cell). The grid is square, so it reaches only to about 55 S at the middle of its edges (further
                           north toward its corners): where the ship is outside the grid the concentration is empty and
                           the distance is still given. Source: University of Bremen (Spreen et al.), asi-AMSR2 v5.4.
""",
    'sst_mur': """  noaa_coastwatch/sst_mur/                     MUR L4 SST (0.01 degree, daily) from NOAA CoastWatch ERDDAP (jplMURSST41),
                           nearest cell and a 0.1 degree box mean, with the product's sea ice fraction. The copy can lag
                           by a few days.
""",
    'chlorophyll_noaa20': """  noaa_coastwatch/chlorophyll_noaa20/          VIIRS NOAA-20 chlorophyll-a, near real time, daily, 4 km
                           (noaacwN20VIIRSchlaDaily) from NOAA CoastWatch ERDDAP. Mostly empty in cloud and low sun; the
                           copy can lag by days to weeks.
""",
    'sst_ostia': """  copernicus_marine/sst_ostia/                 OSTIA L4 SST and sea ice fraction (daily), nearest cell.
""",
    'chlorophyll_copernicus': """  copernicus_marine/chlorophyll_copernicus/    Multi-sensor chlorophyll-a, near real time, daily, 4 km, nearest cell.
""",
    'currents_sea_level': """  copernicus_marine/currents_sea_level/        Absolute dynamic topography, sea level anomaly and geostrophic currents
                           (0.125 degree, daily, altimetry, near real time). The direction is the one the water flows TOWARD.
""",
    'waves': """  copernicus_marine/waves/                     Significant wave height and mean wave direction (the direction the waves
                           come FROM) from the global wave model (0.083 degree, 3-hourly). A model, not an observation.
""",
    'argo': """  argo/argo_profiles_nearby_<date>.csv         Argo profiles within the search radius in the last days, one row per
                           profile, listed once when first seen, with the float model (platform_type, wmo_inst_type) and the
                           shallowest temperature and salinity in the top 15 dbar with their quality flags. Source: Argo GDAC
                           via the Ifremer ERDDAP. data_mode: R real time, A adjusted, D delayed.
  argo/argo_profile_levels_nearby_<date>.csv  Every level of each core profile listed in the file above (one row per
                           level, shallowest first): pressure, temperature and salinity as reported and the adjusted values,
                           each with its quality flag. Join to the profile file on platform_number and cycle_number.
""",
    'argo_bgc': """  argo/argo_bgc_profiles_nearby_<date>.csv     The same for floats with biogeochemical sensors (oxygen, nitrate, pH,
                           chlorophyll, backscatter, PAR). Each sensor gives its shallowest valid value in the top 15 dbar,
                           which can be at a different depth for each sensor (the depth of temperature is pres_dbar), and its
                           own quality flag. This dataset has no data_mode. Near-surface sensor values are often flagged
                           probably bad (3) or bad (4): use the flags. The adjusted values of each sensor (and of temperature
                           and salinity), from the same level as the raw value, are in the InfluxDB point only, not in this
                           file or the levels file.
  argo/argo_bgc_profile_levels_nearby_<date>.csv  Every level of each BGC profile: pressure, temperature, salinity and
                           the biogeochemical sensors, each with its quality flag, as delivered in the Argo synthetic profile.
""",
    'drifters': """  noaa_osmc/drifters/drifters_nearby_<date>.csv Surface drifting buoys (GTS data from NOAA OSMC) within 500 km of the ship: one
                           row per observation, listed once when first seen, with the buoy's WMO number (platform_code), the
                           observation time and age, its position and distance from the ship, the sea surface temperature
                           (sst_degC) and, on buoys with a barometer, the sea level pressure (slp_hPa). Often no drifter is in
                           range and nothing is written. There are no quality flags: a position that jumps away from the
                           buoy's own track is dropped and an impossible value is left empty. Our own drifters cannot be told
                           apart from the others in this feed.
""",
}

ARGO_FLAGS = """  Argo quality flags: 0 not checked, 1 good, 2 probably good, 3 probably bad, 4 bad, 5 changed, 8 estimated or
  interpolated, 9 missing; blank = no value.
"""

README_INFLUX = "If InfluxDB output is enabled the same values are also sent there. These CSV files are the record.\n"

# What each product's provider asks to be said, in the README.txt of the voyage folder. One sentence per provider: a sentence shared
# by several products (the Copernicus four, the two Argo families) is written once. Only the enabled products are credited.
_COPERNICUS = "Generated using E.U. Copernicus Marine Service Information."
_ARGO = ("Argo data were collected and made freely available by the International Argo Program and the national programs that "
         "contribute to it.")
ATTRIBUTION = {
    'sea_ice': "Sea ice: University of Bremen (AMSR2, ASI algorithm).",
    'sst_mur': "Sea surface temperature: MUR, provided by NASA JPL, distributed by NOAA CoastWatch.",
    'chlorophyll_noaa20': "Chlorophyll: VIIRS NOAA-20 from NASA/NOAA, distributed by NOAA NESDIS CoastWatch.",
    'argo': _ARGO,
    'argo_bgc': _ARGO,
    'drifters': "Surface drifter data: NOAA Observing System Monitoring Center (OSMC).",
    'currents_sea_level': _COPERNICUS,
    'waves': _COPERNICUS,
    'chlorophyll_copernicus': _COPERNICUS,
    'sst_ostia': _COPERNICUS,
}
README_TERMS = "Check each source's terms of use before publishing these data further."


def attribution_text(enabled):
    """The attribution paragraph for the enabled products: each provider's sentence once, in the order of config.PRODUCT_NAMES."""
    sentences = []
    for name in enabled:
        if ATTRIBUTION[name] not in sentences:
            sentences.append(ATTRIBUTION[name])
    return textwrap.fill("Attribution: " + " ".join(sentences + [README_TERMS]), width=125) + "\n"


def readme_text(product_names, influx_enabled):
    """The README for the enabled products only, in the order of config.PRODUCT_NAMES."""
    enabled = [n for n in PRODUCT_NAMES if n in product_names]
    text = README_HEAD + "".join(DOCS[n] for n in enabled)
    if "argo" in enabled or "argo_bgc" in enabled:
        text += ARGO_FLAGS
    text += "\n"
    if influx_enabled:
        text += README_INFLUX + "\n"
    return text + attribution_text(enabled)


PRODUCTS = {
    "sea_ice": bremen.fetch_sea_ice,
    "sst_mur": coastwatch.fetch_sst,
    "chlorophyll_noaa20": coastwatch.fetch_ocean_colour,
    "argo": argo.fetch_argo,
    "argo_bgc": argo.fetch_argo_bgc,
    "drifters": osmc.fetch_drifters,
    "currents_sea_level": copernicus.fetch_currents_sea_level,
    "waves": copernicus.fetch_waves,
    "chlorophyll_copernicus": copernicus.fetch_chlorophyll_copernicus,
    "sst_ostia": copernicus.fetch_sst_ostia,
}
NEEDS_ACCOUNT = frozenset({"currents_sea_level", "waves", "chlorophyll_copernicus", "sst_ostia"})


# The files each product writes (the keys of FILES).
PRODUCT_FILES = {
    "argo": ("argo", "argo_levels"),
    "argo_bgc": ("argo_bgc", "argo_bgc_levels"),
}

# The first day of each product's data, for runs that sample the past (the `history` command). Only the products whose provider
# keeps a short archive are listed; the others reach back past any voyage. Read from the Copernicus Marine catalogue on 2026-11-29
# (the near-real-time datasets start on these dates; `chlorophyll_copernicus` keeps about three weeks). A product with no entry has
# no limit. Use `history --ignore-history-limits` if a provider has since extended an archive.
HISTORY_START = {
    "waves": "2022-11-01",
    "sst_ostia": "2024-01-17",
    "currents_sea_level": "2024-07-01",
    "chlorophyll_copernicus": "2026-11-05",
}
