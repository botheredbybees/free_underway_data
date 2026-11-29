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
