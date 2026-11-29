"""What goes into each position-sampled product's NetCDF file.

Each entry: title, the CSV column holding the product's valid time, and the variables as
(csv_column, variable, dtype, units, long_name, standard_name or None, valid_min, valid_max).

The valid ranges are physical sanity bounds, not bounds taken from data. They are written as attributes only: no
value is ever clipped or dropped for being outside them. A standard_name that the CF checker rejects is left out
(with a comment above its entry) and replaced by nothing: long_name and units still describe the variable.
Names for the CoastWatch products follow what the source declares (see docs/source-cf-names.md).
"""

SST_NAME = "sea_surface_foundation_temperature"
ICE_FRACTION = "sea_ice_area_fraction"
CHL_NAME = "mass_concentration_of_chlorophyll_in_sea_water"      # as declared by the VIIRS dataset
CHL_NAME_A = "mass_concentration_of_chlorophyll_a_in_sea_water"

TRAJECTORY_SPECS = {
    "sea_ice": {
        "title": "Sea ice concentration (Bremen AMSR2) at the ship's position",
        "valid_time_col": "product_valid_date",
        "vars": [
            ("sea_ice_concentration_pct", "sea_ice_concentration", "f8", "%", "sea ice concentration at the ship's cell", ICE_FRACTION, 0, 100),
            ("sea_ice_concentration_3x3_mean_pct", "sea_ice_concentration_3x3_mean", "f8", "%", "sea ice concentration, mean of the 3x3 cells around the ship", None, 0, 100),
            ("ice_edge_distance_km", "ice_edge_distance", "f8", "km", "distance to the ice edge (negative inside the ice)", None, -5000, 5000),
        ],
    },
    "sst_mur": {
        "title": "MUR L4 sea surface temperature at the ship's position",
        "valid_time_col": "product_valid_time_utc",
        "vars": [
            ("sst_degC", "sst", "f8", "degree_Celsius", "sea surface temperature, nearest cell", SST_NAME, -2.5, 40),
            ("sst_box_mean_degC", "sst_box_mean", "f8", "degree_Celsius", "sea surface temperature, mean of the 0.1 degree box", None, -2.5, 40),
            ("sea_ice_fraction", "sea_ice_fraction", "f8", "1", "sea ice area fraction in the product", ICE_FRACTION, 0, 1),
        ],
    },
    "chlorophyll_noaa20": {
        "title": "VIIRS NOAA-20 chlorophyll-a at the ship's position",
        "valid_time_col": "product_valid_time_utc",
        "vars": [
            ("chlor_a_mg_m3", "chlor_a", "f8", "mg m-3", "chlorophyll-a concentration, nearest cell", CHL_NAME, 0, 100),
            ("chlor_a_box_mean_mg_m3", "chlor_a_box_mean", "f8", "mg m-3", "chlorophyll-a concentration, mean of the box", None, 0, 100),
            ("chlor_a_box_valid_fraction", "chlor_a_box_valid_fraction", "f8", "1", "fraction of the box cells with a value", None, 0, 1),
        ],
    },
    "chlorophyll_copernicus": {
        "title": "Multi-sensor chlorophyll-a (Copernicus Marine) at the ship's position",
        "valid_time_col": "product_valid_time_utc",
        "vars": [
            ("chlor_a_mg_m3", "chlor_a", "f8", "mg m-3", "chlorophyll-a concentration, nearest cell", CHL_NAME_A, 0, 100),
        ],
    },
    "sst_ostia": {
        "title": "OSTIA sea surface temperature at the ship's position",
        "valid_time_col": "product_valid_time_utc",
        "vars": [
            ("sst_degC", "sst", "f8", "degree_Celsius", "sea surface temperature, nearest cell", SST_NAME, -2.5, 40),
            ("sea_ice_fraction", "sea_ice_fraction", "f8", "1", "sea ice area fraction in the product", ICE_FRACTION, 0, 1),
        ],
    },
    "currents_sea_level": {
        "title": "Sea level and geostrophic currents (Copernicus Marine) at the ship's position",
        "valid_time_col": "product_valid_time_utc",
        "vars": [
            ("adt_m", "adt", "f8", "m", "absolute dynamic topography", "sea_surface_height_above_geoid", -5, 5),
            ("sla_m", "sla", "f8", "m", "sea level anomaly", "sea_surface_height_above_sea_level", -5, 5),
            ("ugos_m_s", "ugos", "f8", "m s-1", "geostrophic eastward velocity", "surface_geostrophic_eastward_sea_water_velocity", -5, 5),
            ("vgos_m_s", "vgos", "f8", "m s-1", "geostrophic northward velocity", "surface_geostrophic_northward_sea_water_velocity", -5, 5),
            ("geostrophic_speed_m_s", "geostrophic_speed", "f8", "m s-1", "geostrophic speed", None, 0, 5),
            ("geostrophic_direction_to_deg", "geostrophic_direction_to", "f8", "degree", "direction the geostrophic current flows toward", None, 0, 360),
        ],
    },
    "waves": {
        "title": "Wave model (Copernicus Marine) at the ship's position",
        "valid_time_col": "product_valid_time_utc",
        "vars": [
            ("sig_wave_height_m", "sig_wave_height", "f8", "m", "significant wave height", "sea_surface_wave_significant_height", 0, 40),
            ("mean_wave_direction_from_deg", "mean_wave_direction_from", "f8", "degree", "mean wave direction the waves come from", "sea_surface_wave_from_direction", 0, 360),
        ],
    },
}


# --- Argo profiles and drifters ---------------------------------------------------------------------------------------
# PROFILE_LEVEL_VARS: the per-level variables, as
# (csv_column, variable, dtype, units, long_name, standard_name or None, valid_min, valid_max, qc_csv_column or None).
# The QC variable is named like its CSV column. Values are written as the CSV gives them (never clipped or rounded).
# A standard_name the CF checker rejects is left out, with a comment, and never replaced by a guess.
PRES = ("pres_dbar", "pres", "f8", "dbar", "sea water pressure", "sea_water_pressure", 0, 12000, "pres_qc")
TEMP = ("temp_degC", "temp", "f8", "degree_Celsius", "sea water temperature", "sea_water_temperature", -2.5, 40, "temp_qc")
PSAL = ("psal_psu", "psal", "f8", "1", "sea water practical salinity", "sea_water_practical_salinity", 0, 50, "psal_qc")
CORE_ADJUSTED = [
    ("pres_adjusted_dbar", "pres_adjusted", "f8", "dbar", "sea water pressure, adjusted", "sea_water_pressure", 0, 12000, "pres_adjusted_qc"),
    ("temp_adjusted_degC", "temp_adjusted", "f8", "degree_Celsius", "sea water temperature, adjusted", "sea_water_temperature", -2.5, 40, "temp_adjusted_qc"),
    ("psal_adjusted_psu", "psal_adjusted", "f8", "1", "sea water practical salinity, adjusted", "sea_water_practical_salinity", 0, 50, "psal_adjusted_qc"),
]
PROFILE_LEVEL_VARS = {
    "argo": [PRES, TEMP, PSAL] + CORE_ADJUSTED,
    "argo_bgc": [
        PRES, TEMP, PSAL,
        ("doxy_umol_kg", "doxy", "f8", "umol kg-1", "dissolved oxygen", "moles_of_oxygen_per_unit_mass_in_sea_water", 0, 600, "doxy_qc"),
        ("nitrate_umol_kg", "nitrate", "f8", "umol kg-1", "nitrate", "moles_of_nitrate_per_unit_mass_in_sea_water", 0, 80, "nitrate_qc"),
        ("ph_total", "ph_total", "f8", "1", "pH on the total scale", "sea_water_ph_reported_on_total_scale", 7, 8.5, "ph_qc"),
        ("chla_mg_m3", "chla", "f8", "mg m-3", "chlorophyll-a concentration", CHL_NAME_A, 0, 50, "chla_qc"),
        ("bbp700_per_m", "bbp700", "f8", "m-1", "particle backscattering at 700 nm", None, 0, 0.1, "bbp700_qc"),
        ("downwelling_par_umol_quanta_m2_s", "downwelling_par", "f8", "umol m-2 s-1", "downwelling photosynthetically available radiation, micromoles of quanta",
         None, 0, 5000, "par_qc"),
    ],
}
PROFILE_TITLES = {"argo": "Argo float profiles (core) near the ship", "argo_bgc": "Argo biogeochemical float profiles near the ship"}

# Per-profile variables from the profile CSV: (csv_column, variable, units, long_name). None of them is a coordinate.
PROFILE_FLOAT_VARS = [
    ("profile_age_days", "profile_age_days", "days", "age of the profile when the ship first saw it"),
    ("distance_km", "distance_from_ship_km", "km", "distance from the ship to the profile when first seen"),
    ("ship_latitude", "ship_latitude", "degrees_north", "ship latitude when the profile was first seen"),
    ("ship_longitude", "ship_longitude", "degrees_east", "ship longitude when the profile was first seen"),
]
PROFILE_TIME_VARS = [
    ("first_seen_utc", "first_seen_time", "time the profile was first seen (UTC)"),
    ("ship_time_utc", "ship_time", "time of the ship position (UTC)"),
]
PROFILE_TEXT_VARS = [
    ("platform_type", "platform_type", "float model"),
    ("wmo_inst_type", "wmo_inst_type", "WMO instrument type code"),
    ("data_mode", "data_mode", "Argo data mode (R real time, A adjusted, D delayed mode)"),
    ("source", "source", "data source"),
]

TITLE_DRIFTERS = "Surface drifting buoys (NOAA OSMC) near the ship"
# Per-observation variables of the drifter file: (csv_column, variable, units, long_name, standard_name or None, valid_min, valid_max).
DRIFTER_VARS = [
    ("sst_degC", "sst", "degree_Celsius", "sea surface temperature", "sea_water_temperature", -2.5, 40),
    ("slp_hPa", "slp", "hPa", "sea level pressure", "air_pressure_at_mean_sea_level", 850, 1100),
    ("distance_km", "distance_from_ship_km", "km", "distance from the ship when first seen", None, None, None),
    ("observation_depth_m", "observation_depth", "m", "depth of the temperature observation", None, None, None),
    ("obs_age_hours", "obs_age", "hours", "age of the observation when first seen", None, None, None),
    ("ship_latitude", "ship_latitude", "degrees_north", "ship latitude when the observation was first seen", None, None, None),
    ("ship_longitude", "ship_longitude", "degrees_east", "ship longitude when the observation was first seen", None, None, None),
]
DRIFTER_TIME_VARS = [
    ("first_seen_utc", "first_seen_time", "time the observation was first seen (UTC)"),
    ("ship_time_utc", "ship_time", "time of the ship position (UTC)"),
]
