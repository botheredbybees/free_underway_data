Golden test: the package against the legacy sidecar script
=========================================================

TWO DOCUMENTED DIVERGENCES

1. The chlorophyll dataset (2026-11-29, final review I7)
  The VIIRS chlorophyll dataset moved: the old address (coastwatch.pfeg.noaa.gov, nesdisVHNnoaa20chlaDaily) answers 302 to the new
  one (coastwatch.noaa.gov, noaacwN20VIIRSchlaDaily). The legacy script still asks the old address; the package asks the new one.
  So, and only so: RecordedNet answers the new address from the old address's recorded answer (the server returns the same data;
  the recording followed the redirect), and the comparison puts three things of the package side into the legacy wording first:
  the `source` column of the chlorophyll_noaa20 CSV rows, the `dataset` tag of the chlorophyll_noaa20 InfluxDB points (the Influx
  output has no source field), and the chlorophyll URL in the list of requested URLs (fixtures.legacy_*). Every other file, line and
  state entry must still be identical byte for byte, and test_the_chlorophyll_divergence_is_real_and_limited_to_the_dataset_names
  checks both that the raw package output carries the new names and that nothing else is rewritten.

2. The lag field (2026-12-04)
  The package's InfluxDB points for Argo (argo_profiles), Argo BGC (argo_bgc_profiles) and drifters carry one more field,
  `lag_from_ship_hours`, which the legacy script does not write. The comparison takes that field out of the package's lines first
  (fixtures.legacy_lines) and the lines must then be identical; test_the_lag_field_is_real_and_limited_to_the_argo_and_drifter_points
  checks that the raw lines do carry it, that only those three measurements do, and that nothing else is rewritten. The CSV files
  are unchanged.

What it proves
  The package writes the same CSV files, the same InfluxDB lines (and the same backfill lines) and the same final state as the
  legacy script it was built from, given the same server answers, clock, position and Copernicus data. Only the README.txt the
  job writes differs, on purpose, and is not compared. Printed result strings are not compared either.

Run
  .venv/bin/pytest tests/golden -q
  The legacy script is kept in tests/golden/legacy/ (satellite_and_argo_sidecars.py and the two modules it imports), frozen: only
  ticket references, internal names and internal addresses were removed from it (tests/test_scrub.py), nothing that changes what it
  writes. LEGACY_SIDECAR_DIR=<directory> uses another copy instead.

What is kept in the repository, and under whose terms
  responses/ holds recorded answers from three public servers, used only by these tests (never by the tool, and not in the installed
  package), about 290,000 bytes in all. A test (tests/test_recorded_answers_size.py) fails when they pass 300,000 bytes, so they
  cannot grow unnoticed. They are the providers' data and the providers' terms apply:
    NOAA CoastWatch ERDDAP, MUR sea surface temperature (jplMURSST41, JPL, NASA MEaSUREs) and VIIRS NOAA-20 chlorophyll (NASA/NOAA
      NESDIS CoastWatch). Terms: https://coastwatch.pfeg.noaa.gov/erddap/ and https://coastwatch.noaa.gov/erddap/ (each dataset's
      `license` and `acknowledgement`). Acknowledgement: "Sea surface temperature: MUR, provided by JPL under support by the NASA
      MEaSUREs program, distributed by NOAA CoastWatch."
    Ifremer ERDDAP, Argo (ArgoFloats, ArgoFloats-synthetic-BGC). Terms: https://argo.ucsd.edu/data/acknowledging-argo/. Acknowledgement:
      "These data were collected and made freely available by the International Argo Program and the national programs that
      contribute to it."
    NOAA OSMC ERDDAP, drifting buoys (OSMC_flattened). Terms: https://osmc.noaa.gov/erddap/ (data produced by NOAA, CC0 1.0).
  docs/terms.md says the same.

Inputs
  responses/            Real answers from the Ifremer, NOAA CoastWatch and NOAA OSMC ERDDAP servers (text, one file per URL, named by the
                        SHA-1 of the URL), index.json (URL -> file, or URL -> the error text of an HTTP 400/404) and meta.json (the
                        fixed `now`, the ship position, what was tried). Replayed by fixtures.RecordedNet; an unrecorded URL is an error.
  Sea ice               The Bremen file is not recorded: a synthetic polar-stereographic grid (noisy ice around the ship, a land block) is
                        written for each implementation into its own cache directory, under the name of the day before `now`.
  Copernicus            `cmems_open` is replaced on both implementations by the same fake dataset per dataset ID.
  Position              Both read the same one-row position CSV, five minutes before `now` (it sits at the relative path the legacy script
                        reads, fixtures.POSITION_FILE).
  Argo limits           ARGO_MAX_NEW_PER_RUN and ARGO_BGC_MAX_NEW_PER_RUN are set to 3 and 2 on both implementations, so only a few
                        profiles have their levels fetched and the recording stays small.

Re-recording (needs the internet; the answers and so the expected files change, the comparison does not)
  .venv/bin/python tests/golden/record.py
  It tries candidate positions until core Argo, Argo BGC and drifters each have at least one new row, and records that position
  (or two positions, run in sequence into the same tree and state, if no single one has all three).

Recorded on 2026-11-29: one position (-45.0, 150.0), now 2026-11-29T05:36:33Z. All five servers answered; no gaps.
Re-recorded on 2026-11-30: the one levels answer of the biogeochemical profile (platform 2903453, cycle 130), now asked for with the
  adjusted and adjusted-flag variables as well; its raw columns equal the first recording's, and it holds real adjusted values.

What the recorded data cannot reach
  The recorded Argo and drifter data contain no tag value that needs InfluxDB tag escaping (a comma, a space, an equals sign or a
  backslash), and every recorded drifter position is consistent with its own track. So this golden suite cannot catch a change to
  tag escaping or to the drifter speed gate. Those are covered by the unit tests (the escape tests in tests/test_influx.py and
  tests/test_osmc.py::test_position_is_consistent_rules). The Bremen grid is synthetic, so the sea ice numbers show that the
  package computes what the legacy code computes on that grid, not that either is right for a real Bremen file.

The comparison can fail (test_the_comparison_can_fail and test_the_influx_and_state_comparisons_can_fail): a changed character
in a copy of an output file, a package run with a different number formatter, and a package run with altered InfluxDB lines are
each reported as a difference. If the golden test fails, the package differs from the legacy script: fix the package, never this test.
