# CF names declared by the CoastWatch ERDDAP datasets

Read from the live ERDDAP metadata on 2026-11-29 (`https://coastwatch.pfeg.noaa.gov/erddap/info/jplMURSST41/index.csv` and
`https://coastwatch.noaa.gov/erddap/info/noaacwN20VIIRSchlaDaily/index.csv`, attribute rows only). Variables with no `standard_name` attribute are listed with `-`.

| Dataset | Variable | Declared `standard_name` | `units` |
|---|---|---|---|
| jplMURSST41 | time | time | seconds since 1970-01-01T00:00:00Z |
| jplMURSST41 | latitude | latitude | degrees_north |
| jplMURSST41 | longitude | longitude | degrees_east |
| jplMURSST41 | analysed_sst | sea_surface_foundation_temperature | degree_C |
| jplMURSST41 | analysis_error | - | degree_C |
| jplMURSST41 | mask | land_binary_mask | - (no units attribute) |
| jplMURSST41 | sea_ice_fraction | sea_ice_area_fraction | 1 |
| noaacwN20VIIRSchlaDaily | time | time | seconds since 1970-01-01T00:00:00Z |
| noaacwN20VIIRSchlaDaily | altitude | altitude | m |
| noaacwN20VIIRSchlaDaily | latitude | latitude | degrees_north |
| noaacwN20VIIRSchlaDaily | longitude | longitude | degrees_east |
| noaacwN20VIIRSchlaDaily | chlor_a | mass_concentration_of_chlorophyll_in_sea_water | mg m^-3 |

Notes for the code:

- `fetch_sst` reads `analysed_sst` and `sea_ice_fraction`. It accepts `degree_C`, `degree_Celsius` and `degrees_C` for the SST units check.
- `fetch_ocean_colour` reads `chlor_a`. The server writes its units as `mg m^-3`; the ported test's fake CSV uses `mg m-3`. The fetcher accepts both spellings and refuses any other unit (`ProductError`).
