# How well do the context products match the ship? Study and recommended settings

Results as at 3 December 2026. This is an independent pairing study, not a run of the package: separate scripts fetched the same source datasets, applied the same no-look-ahead rule, paired each ship hour with the product at a wide window, and filtered afterwards to find the lowest-RMS settings. The package's own output has not yet been compared with the ship, so its errors may differ from those below. The recommendations are for the settings in `docs/products.md`; they are not yet applied as defaults.

## Aim

When a voyage has no instrument on board for a quantity, which satellite, model or in-situ product can stand in, and with what download settings (distance, time lag, box size, product age, hold time)? Settings were chosen on lowest RMS error against the ship's own measurement, "the most accurate data which could be plugged in in lieu of having an instrument on board".

## Data and method

- **Ships:** 19 voyages of one Antarctic research vessel, called "the Antarctic vessel" below (2023 to 2026), 8 RV Investigator voyages (2019 to 2024), 2 Polarstern and 1 Kronprins Haakon voyage. RSV Agulhas II data were kept out of the agreement tests.
- **Exclusions:** Antarctic vessel hours on one voyage before 2 January 2025.
- **Gating:** The Antarctic vessel's data are gated on the SBE38 intake flow from 4 September 2025. Earlier data from that vessel and all other vessels use vessel quality control only.
- **Pairing:** pairs were built once at the widest window and filtered afterwards. There is no look-ahead: a daily product is available from its stamp plus one day.
- **Choice rule:** the lowest-RMS setting with at least 30 pairs and at least 15 days or 5 voyages (Argo and drifters). Uncertainty is a 95% interval from 1000 bootstrap resamples by voyage. Strata were latitude band, wind band and wave height band.
- **Products tested:** OSTIA and MUR sea surface temperature; drifter SST; Argo temperature and salinity; DUACS geostrophic currents; Copernicus total surface currents; Copernicus wave model; OLCI chlorophyll; OSTIA and Bremen AMSR2 sea ice.

## Results

### Sea surface temperature

| Product | Best setting | RMS vs ship |
|---|---|---|
| OSTIA L4 | nearest cell or ±0.1° box, newest daily product, at most 2 days old | 0.48 °C (Antarctic vessel 0.40, Investigator 0.39) |
| MUR | nearest cell or ±0.1° box, newest, at most 3 days old | 0.55 °C (Antarctic vessel 0.43, Investigator 0.41) |
| Drifter SST | within 50 km and 3 h | 0.32 °C (95% 0.23 to 0.43), 159 pairs, 12 voyages |

- OSTIA and MUR are not significantly different over 11 voyages (difference −0.067 °C, 95% −0.152 to +0.014). Each extra day of age adds 9 to 14% error.
- Both fail in Arctic open water (0.8 to 1.2 °C) and at fronts. Dropping hours with a gradient above 0.5 °C per 10 km removes 5% of hours and improves the all-voyage RMS (OSTIA 0.48 to 0.44, MUR 0.55 to 0.48). It gives no benefit on the Antarctic vessel's data alone.

### Argo profiles

| Quantity | Best setting | RMS vs ship |
|---|---|---|
| Salinity at 5 dbar | 25 km, 120 h | 0.11 (0.07 to 0.14), 63 pairs, 20 voyages |
| Temperature at 5 dbar | 25 km, 120 h | 0.58 °C (0.35 to 0.80), 70 pairs, 21 voyages |

Windows tighter than these have under 30 pairs, so no setting is quoted for them. Matches are sparse and indicative.

### Currents

| Product | Setting | Result |
|---|---|---|
| DUACS geostrophic vs the Antarctic vessel's wave radar current | product 1 to 2 days old, ±0.25° box, no hold | RMS 0.255 m/s (0.22 to 0.27) against 0.311 for zero current; skill 0.33 (0.24 to 0.45); 3,965 hours, 14 voyages |
| Copernicus total current (hourly) vs the same radar current | 24 h lag, 3×3 box | RMS 0.242 against DUACS 0.234; difference +0.008 (−0.012 to +0.028) |

- **Reference choice:** use the Antarctic vessel's radar current as the reference. The OS150 and OS38 ADCPs are not usable. OS38 has skill 0, and radar against OS150 differs by 0.63 m/s on 743 shared hours.
- **Weak spots:** the product fails within about 20° of the equator and on tidal shelves (r about 0), in light wind below 5 m/s, and in strong wind. Radar RMS is 0.31 m/s above 12 m/s wind and 0.23 below 5 m/s.
- **Total current latency:** the hourly total current is updated once a day, with the series running to the previous day, and day −1 fields are provisional (Copernicus manuals CMEMS-MOB-PUM-015-003 and QUID-015-003). A ship hour is therefore available the next day at best. The same-hour case (RMS 0.198, a gain of 0.039 m/s over DUACS) cannot be had. At 48 h the total product is worse than DUACS by 0.026 m/s (0.013 to 0.040).
- **Tide:** subtracting the tide changes little at any lag.
- **Speed log:** the Doppler speed log ($VDVBW, three voyages) correlates with the radar current (r 0.83 over 68 steady hours) but reads about 0.25 m/s too much speed through water and only gives the along-keel component. It is not usable as a reference without calibration and a deep-water ground velocity.

### Waves

Copernicus wave model against the Antarctic vessel's wave radar (lag 1 to 2 h, box ±3 cells, no hold): Hs RMS 0.76 m (0.67 to 0.86), r 0.88, model high by 0.16 m, 1,256 hours, 13 voyages. Above 5 m Hs the RMS is 1.3 m and the bias −0.35 m, so the product needs a bias correction at high sea states.

### Chlorophyll

OLCI 4 km, night hours only, ±0.5° box: pooled r 0.38, and 0.58 to 0.87 within five of eight Investigator voyages. Levels differ by a voyage-specific factor. The ship fluorometers are uncalibrated and not quality controlled, so the comparison cannot support a substitute without a calibration.

**These results are for the OLCI product only.** The package's `chlorophyll_copernicus` uses the multi-sensor product (`cmems_obs-oc_glo_bgc-plankton_nrt_l3-multi-4km_P1D`), which this study did not test, because the multi-sensor multi-year product has no usable service. The package's other chlorophyll product, `chlorophyll_noaa20` (VIIRS NOAA-20), was not tested either.

### Sea ice

Observer total concentration (ASPeCt, tenths converted to percent) against the Bremen AMSR2 3.125 km product.

| Set | n | Bias / RMS / r (valid on the day) | Bias / RMS / r (1 day old) |
|---|---|---|---|
| Aurora Australis 2012/13, spring pack | 193 | −1.0 / 17.5 / 0.75 | +0.7 / 17.4 / 0.71 |
| Xue Long 2, Ross Sea, autumn 2025 | 271 | −6.9 / 28.1 / 0.67 | −10.4 / 31.3 / 0.65 |
| Antarctic vessel DMV, autumn 2025 | 292 | −27.8 / 42.3 / 0.54 | −27.9 / 45.4 / 0.40 |
| All | 756 | −13.5 / 32.4 / 0.74 | −14.3 / 35.0 / 0.70 |

- Where observers saw 85 to 100% ice, Bremen read 92%, 84% and 27% in the three sets. The Antarctic vessel voyage was in autumn freeze-up and the marginal zone, where thin new ice is under-read by passive microwave. OSTIA (RMS 35.5, bias −21 on the same voyage) and MUR (almost no matches) did no better.
- In open water (observer under 15%) Bremen is fine (RMS under 17).
- Of 49 Camera_2 frames from the Antarctic vessel's OSIA system labelled by eye, 15 differ from the observer by 30 points or more, mostly with the observer higher. Observer times are UTC. A single frame against an hourly estimate, the observers' wider view and fog are possible causes; none were tested. The frame labels are not blind and are not a clean reference.
- Observers see about 1 km, by day only, and the DMV records are not quality controlled.

## Recommendations

1. **SST:** use OSTIA or MUR, nearest cell or a ±0.1° box, the newest daily product, no more than 2 days old (3 for MUR). Quote an error of about 0.4 to 0.5 °C, and flag fronts and Arctic open water. Offer the front filter as an option, not a default.
2. **Drifter SST:** match within 50 km and 3 h. Argo: 25 km and 120 h at 5 to 10 dbar, quoted as indicative (0.11 for salinity, 0.58 °C for temperature).
3. **Currents:** keep DUACS geostrophic, a ±0.25° box, product 1 to 2 days old. Quote RMS 0.25 m/s against a 0.31 zero-current baseline. Do not offer it near the equator, on tidal shelves or in light wind without a warning. Do not make the hourly total current a default: with its real one-day delay it is no better than DUACS. Leave it as an opt-in extra.
4. **Waves:** use the Copernicus wave model, ±3 cells, product 1 to 2 h old. State the high bias at low Hs and the low bias above 5 m.
5. **Chlorophyll:** do not present satellite chlorophyll as a substitute for a ship fluorometer until the ship sensors are calibrated. The test used OLCI only, so it says nothing about the package's `chlorophyll_copernicus` (multi-sensor) or `chlorophyll_noaa20`.
6. **Sea ice:** do not recommend a satellite product as a substitute. Passive-microwave concentration is adequate in open water and consolidated pack and poor in freeze-up and marginal ice. Show the error by season and ice state, and keep observer data as the reference.
7. **Reference choice:** on the Antarctic vessel use the radar current, not the ADCPs.
8. **Next data to add:** a calibrated speed through water with a deep-water ground velocity; more voyages with speed log and attitude data; temperate and tropical voyages, which the current set does not cover; the latest voyage's OSIA frames once they are off the ship.

## Limits of this study

- Sample sizes for Argo, chlorophyll and ice are small, and the intervals are wide.
- The Antarctic vessel's data before September 2025 are not gated on intake flow.
- The voyages are Southern Ocean and Arctic. Results should not be assumed for temperate or tropical waters.
- The ice tests use three voyages and one hemisphere.
- The speed log and OSIA findings are first looks.

## Data licences and attribution

The values from OSTIA, MUR, DUACS, the Copernicus wave and current products, OLCI, Bremen AMSR2, Argo and the drifters are satellite, model, Argo or drifter values found for the ship's position. They are not ship measurements. This page holds no data; it reports how closely those values matched the ship's own.

Ship data: Investigator, Polarstern and Kronprins Haakon data are CC BY 4.0. RSV Agulhas II data were not used in any result here.

### Products tested and the package's products

| Study product | Dataset the study used | Package product | Same dataset? |
|---|---|---|---|
| DUACS geostrophic currents | `cmems_obs-sl_glo_phy-ssh_nrt_allsat-l4-duacs-0.125deg_P1D`; the multi-year version for older voyages | `currents_sea_level` | Yes for the near-real-time one |
| Wave model | `cmems_mod_glo_wav_anfc_0.083deg_PT3H-i` | `waves` | Yes |
| OSTIA SST | `METOFFICE-GLO-SST-L4-NRT-OBS-SST-V2`; `C3S-GLO-SST-L4-REP-OBS-SST` for 1982 to 2024 | `sst_ostia` | The near-real-time one is the same. The package does not use the reprocessed one. |
| MUR SST | NOAA CoastWatch `jplMURSST41` | `sst_mur` | Yes |
| Sea ice | Bremen AMSR2 3.125 km, v5.4 | `sea_ice` | Yes |
| Argo, drifters | Ifremer ERDDAP `ArgoFloats` and `ArgoFloats-synthetic-BGC`; NOAA OSMC `OSMC_flattened` | `argo`, `argo_bgc`, `drifters` | Yes |
| Chlorophyll | OLCI 4 km: `cmems_obs-oc_glo_bgc-plankton_nrt_l3-olci-4km_P1D` and the multi-year equivalent | `chlorophyll_copernicus` | No. The package uses `cmems_obs-oc_glo_bgc-plankton_nrt_l3-multi-4km_P1D`. |
| Total current | `cmems_obs-mob_glo_phy-cur_nrt_0.25deg_PT1H-i` | none | Not in the package |

### Account for the Copernicus products

The package's Copernicus products (`currents_sea_level`, `waves`, `sst_ostia`, `chlorophyll_copernicus`) need a free Copernicus Marine account, personal to the user. `docs/terms.md` says how to set it up.

### Attribution lines

Each product's provider terms apply, and `docs/terms.md` has the full guidance. The attribution lines for the products used:

- **Copernicus Marine** (OSTIA, DUACS currents, Copernicus total currents, waves, OLCI chlorophyll): "Generated using E.U. Copernicus Marine Service Information", followed by the DOI of each dataset used. The DOIs are on each dataset's page at <https://data.marine.copernicus.eu> and are not listed here. The OSTIA reprocessed product's file attributes say the Copernicus Climate Change Service data policy applies.
- **University of Bremen** (AMSR2 sea ice): "Sea ice concentration: University of Bremen, AMSR2 ASI algorithm, version 5.4 (Spreen, G., L. Kaleschke, and G. Heygster (2008), Sea ice remote sensing using AMSR-E 89 GHz channels, J. Geophys. Res., 113, C02S03, doi:10.1029/2005JC003384)."
- **NOAA CoastWatch** (MUR): "Sea surface temperature: MUR, provided by JPL under support by the NASA MEaSUREs program, distributed by NOAA CoastWatch." The dataset says its data may contain inaccuracies and are not intended for legal use.
- **Argo**: "These data were collected and made freely available by the International Argo Program and the national programs that contribute to it. (https://argo.ucsd.edu, https://www.ocean-ops.org). The Argo Program is part of the Global Ocean Observing System." The profiles were fetched live from the Ifremer ERDDAP on 2 December 2026, not from a monthly snapshot, so the general Argo DOI applies: "Argo (2000). Argo float data and metadata from Global Data Assembly Centre (Argo GDAC). SEANOE." <https://doi.org/10.17882/42182> (see <https://argo.ucsd.edu/data/acknowledging-argo/>).
- **NOAA OSMC** (drifter SST): "Surface drifter data: NOAA Observing System Monitoring Center (OSMC), data from the Global Telecommunication System." These data are released under CC0 1.0.
