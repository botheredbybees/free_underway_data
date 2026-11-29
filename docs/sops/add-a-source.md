# SOP: Add a data source (a new product)

Who: Maintainer (a programmer who can read and write Python; no knowledge of this tool is assumed)
Time: 3 to 5 hours for a source served as an ERDDAP table or a plain file; a day or more for a source that needs an account

## Purpose

Add one new product to the tool: a function that fetches a value at the ship's position, registered in every place the rest of the
tool looks, with tests, a smoke test, NetCDF and InfluxDB descriptions and documents. The worked example adds a made-up product,
`sst_demo`, end to end. Its code is kept in `examples/add_a_source/` and is run by the test suite, so what this page shows is what
was tested.

## When to use it

- A free public source has a value (or a list of observations) that belongs at the ship's position, and the ship's data officers
  want it beside the other products.

Not for a new place to send the rows to: that is [Add an output](add-an-output.md). Not for a new way to find the voyage or the position
(an adapter, see `docs/adapters.md`). Do not add a source whose terms do not allow a ship's data officer to use it, or one that needs
a paid or restricted account: ask first (see `CONTRIBUTING.md`).

## Before you start

You need:

- A copy of the repository with the development environment ([docs/development.md](../development.md)); the suite passes before you start.
- The address of the source, its terms of use ([terms](../terms.md) shows what is written for each existing source), and one real answer
  from it for a point at sea (step 10 shows how to save one).
- The names, decided now because they appear in files and in other people's scripts:

  | Name | Rule | For `sst_demo` |
  |---|---|---|
  | The product name | lower case, letters, digits and `_`; it is the setting under `products:`, the name in the summary line and the first part of the file name | `sst_demo` |
  | The folder | `<source folder>/<product>`, one folder per data source and one per product inside it | `example_erddap/sst_demo` |
  | The columns | the first four are always `run_time_utc`, `ship_time_utc`, `ship_latitude`, `ship_longitude`; then the product's valid time (`product_valid_time_utc`) and its age (`product_age_days`), the values with their units in the name (`_degC`, `_mg_m3`), and `source` last | see step 3 |

Choose the closest existing source to copy from:

| Your source is | Copy the shape of | Needs an account |
|---|---|---|
| An ERDDAP griddap table (a box of cells) | `sources/coastwatch.py` (this is what the example does) | No |
| An ERDDAP tabledap table (a list of observations, "seen once") | `sources/osmc.py` and `sources/argo.py` (they keep a list in `state`) | No |
| A file you download and read (an image or a grid) | `sources/bremen.py` (it keeps downloads in `cache_dir`) | No |
| A Copernicus Marine dataset | `sources/copernicus.py`; the name goes in `NEEDS_ACCOUNT` too | Yes, free |

**The contract of a fetcher.** The runner calls it once per run for every product the configuration names:

```
fetch(now, pos, net, state=None, options=None, cache_dir=..., **_) -> list of (subproduct, columns, row)
```

| Argument or result | What it is |
|---|---|
| `now` | the time of the run, UTC, with a time zone |
| `pos` | `(time, latitude, longitude)` of the ship's position: a UTC time and decimal degrees (north and east positive) |
| `net` | the network object. Use `net.get(url)`: it counts the bytes (the summary line says `downloaded N KB`), tries again after a server error, never tries again a host that did not answer, and raises `ProductError` for an HTTP 404 or 400. Never call `requests` yourself. In a test it is replaced by a stub that has a `get(url)` method. |
| `state` | a dictionary that is saved in the state file between runs, for "seen once" logic (Argo and drifters keep the list of what they already wrote). A new key you add is **not** emptied when a new voyage starts (see "If it goes wrong"). |
| `options` | the product's own settings from the configuration, a dictionary (empty if none) |
| `cache_dir` | a folder for downloaded files |
| `**_` | absorbs the arguments this product does not use. Keep it, so that a new argument added later does not break your function. |
| result | a list of `(subproduct, columns, row)`. `subproduct` is the name that picks the file (usually the product name; Argo also returns `argo_levels`). `columns` is the ordered list of column names. `row` is a dictionary of text values; a column missing from it is written empty. An empty list is a normal answer (no float in range): it is reported as `ok: 0 row(s)` and nothing is written. |
| **empty value** | no value is the empty text `''`, **never 0** and never a held-forward or interpolated number. `util.fnum(None)` and `fnum(float('nan'))` give `''`. A product with no value at the ship (cloud, ice, land) still returns its row, with the valid time, the age and the source filled in. |
| **a source problem** | raise `errors.ProductError('what is wrong')`: a wrong unit, no cells returned, a changed column. The runner prints `error: <message>` for this product only, stores it in the state file's `status` block, and still runs the others. Any other exception is caught too and reported as `error: <Type>: <message>`, but a `ProductError` with a plain message is what the data officer's SOPs expect. |

## Steps

1. Start from a clean copy, on a new branch, and run the whole suite. Note the numbers.

   ```bash
   git switch -c add-sst-demo
   .venv/bin/pytest -q
   ```

   ```
   ........................................................................ [ 22%]
   ...
   364 passed, 11 skipped, 14 deselected in 68.51s (0:01:08)
   ```

   (Your numbers will be higher, because tests are added over time.) If it does not pass now, stop and fix that first.

2. Write the test first. The test needs no internet: a stub stands in for `net`, and it answers with the text a real server sends. Copy the
   example test into `tests/`, under the name you want (`tests/test_sst_demo.py`), and change its import line to point at the
   place the fetcher will live:

   ```bash
   cp examples/add_a_source/test_example_sst_demo.py tests/test_sst_demo.py
   sed -i 's/^from sst_demo import/from free_underway_data.sources.sst_demo import/' tests/test_sst_demo.py
   .venv/bin/pytest tests/test_sst_demo.py -q
   ```

   ```
   ERROR tests/test_sst_demo.py
   E   ModuleNotFoundError: No module named 'free_underway_data.sources.sst_demo'
   ```

   It fails because there is no fetcher yet, which is the point. These are its first tests: a normal answer gives one row with every
   column; an answer with no value gives an empty field and not a zero; a source problem (a wrong unit, no cells, an HTTP error)
   is a `ProductError`. (The fourth test runs the fetcher through the real runner and writes a CSV.)

   ```python
   ANSWER = ('time,latitude,longitude,sst\nUTC,degrees_north,degrees_east,degree_C\n'
             '2026-11-26T12:00:00Z,-43.27,147.56,15.5\n2026-11-26T12:00:00Z,-43.28,147.57,15.3\n')
   NO_VALUE = ('time,latitude,longitude,sst\nUTC,degrees_north,degrees_east,degree_C\n'
               '2026-11-26T12:00:00Z,-43.27,147.56,NaN\n2026-11-26T12:00:00Z,-43.28,147.57,NaN\n')
   WRONG_UNITS = ANSWER.replace('degree_C', 'K')


   class Answer:
       def __init__(self, text):
           self.text, self.content = text, text.encode()


   class StubNet:
       """Stands in for free_underway_data.net.Net: returns one canned answer, or raises what it was given."""

       def __init__(self, answer):
           self.answer, self.urls, self.bytes = answer, [], 0

       def get(self, url):
           self.urls.append(url)
           if isinstance(self.answer, Exception):
               raise self.answer
           return Answer(self.answer)


   def test_a_normal_answer_gives_one_row_with_every_column():
       net = StubNet(ANSWER)
       [(sub, columns, row)] = fetch_sst_demo(NOW, POS, net)
       assert sub == 'sst_demo' and columns == SST_DEMO_COLUMNS
       assert row['sst_demo_degC'] == '15.5'                      # the nearest cell to the ship
       assert row['product_valid_time_utc'] == '2026-11-26T12:00:00Z'
       assert row['product_age_days'] == '1.32'
       assert row['box_cells'] == '2'
       assert row['ship_latitude'] == '-43.26912' and row['run_time_utc'] == '2026-11-27T19:45:00Z'
       assert set(columns) <= set(row)
       assert 'erddap.example.org' in net.urls[0] and '%5B' in net.urls[0]      # the brackets are percent-encoded


   def test_no_value_is_an_empty_field_never_a_zero():
       [(_sub, _columns, row)] = fetch_sst_demo(NOW, POS, StubNet(NO_VALUE))
       assert row['sst_demo_degC'] == ''
       assert row['box_cells'] == '2' and row['product_valid_time_utc']          # the rest of the row is still there


   @pytest.mark.parametrize("answer, message", [
       (WRONG_UNITS, "units are 'K'"),
       ('time,latitude,longitude,sst\nUTC,degrees_north,degrees_east,degree_C\n', "returned no cells"),
       (ProductError("HTTP 404 from the server"), "HTTP 404"),
   ])
   def test_a_source_problem_is_a_product_error(answer, message):
       with pytest.raises(ProductError, match=message):
           fetch_sst_demo(NOW, POS, StubNet(answer))
   ```

3. Write the fetcher: `src/free_underway_data/sources/sst_demo.py`. The example is a complete one; copy it and change the dataset, the
   address, the variables and the columns. Read it once: it asks the (made-up) server for a box of cells round the ship, checks the
   unit, takes the nearest cell, fills the common columns, and puts the valid time, the age and the source in the row.

   ```bash
   cp examples/add_a_source/sst_demo.py src/free_underway_data/sources/sst_demo.py
   .venv/bin/pytest tests/test_sst_demo.py -q
   ```

   ```
   ......                                                                   [100%]
   6 passed in 0.14s
   ```

   ```python
   """A fictional product, `sst_demo`, used to teach docs/sops/add-a-source.md.

   It asks a made-up ERDDAP server (erddap.example.org does not exist) for the sea surface temperature in a small box around the
   ship, the same way src/free_underway_data/sources/coastwatch.py does for the real MUR product.
   """
   from free_underway_data.common import COMMON, common_fields
   from free_underway_data.errors import ProductError
   from free_underway_data.net import erddap_url, parse_erddap_csv
   from free_underway_data.util import age_days, box_stats, fnum, parse_time

   DEMO_SERVER = 'https://erddap.example.org/erddap'
   DEMO_DATASET = 'demoSST'
   BOX_DEG = 0.05
   SST_DEMO_COLUMNS = COMMON + ['product_valid_time_utc', 'product_age_days', 'sst_demo_degC', 'box_cells', 'source']


   def fetch_sst_demo(now, pos, net, state=None, options=None, **_):
       lat, lon = pos[1], pos[2]
       sel = f'[(last)][({lat - BOX_DEG:.3f}):({lat + BOX_DEG:.3f})][({lon - BOX_DEG:.3f}):({lon + BOX_DEG:.3f})]'
       url = erddap_url(DEMO_SERVER, DEMO_DATASET, 'griddap', f'sst{sel}')
       _, units, rows = parse_erddap_csv(net.get(url).text)
       if units.get('sst') != 'degree_C':
           raise ProductError(f"{DEMO_DATASET} sst units are {units.get('sst')!r}, expected degree_C")
       if not rows:
           raise ProductError(f'{DEMO_DATASET} returned no cells')
       valid = parse_time(rows[0]['time'])
       sst, _box_mean, _valid_fraction = box_stats(rows, 'sst', lat, lon)
       row = common_fields(now, pos)
       row.update({'product_valid_time_utc': rows[0]['time'], 'product_age_days': fnum(age_days(now, valid), 2),
                   'sst_demo_degC': fnum(sst, 3), 'box_cells': str(len(rows)), 'source': f'Example ERDDAP {DEMO_DATASET}'})
       return [('sst_demo', SST_DEMO_COLUMNS, row)]
   ```

   The product does not exist yet as far as the rest of the tool is concerned: nothing runs it, no file layout, no documentation, and the
   whole suite still passes (the registration tests only look at products the tool already lists). That is why steps 4 to 9 matter:
   most forgotten places are caught by a test, but not all of them (the table in "If it goes wrong" says which).

4. Register the product. Do one place at a time and run the suite after each, so you see which test guards which place. All of
   this is in `src/free_underway_data/`.

   a. `config.py`: the name, **at the end** of `PRODUCT_NAMES`. The order of this list is the order of the products in the README
      file the tool writes and must be the order of `registry.PRODUCTS` (a test checks it).

      ```diff
      --- a/src/free_underway_data/config.py
      +++ b/src/free_underway_data/config.py
      @@ -8,3 +8,3 @@ import yaml
       PRODUCT_NAMES = ("sea_ice", "sst_mur", "chlorophyll_noaa20", "argo", "argo_bgc", "drifters",
      -                 "currents_sea_level", "waves", "chlorophyll_copernicus", "sst_ostia")
      +                 "currents_sea_level", "waves", "chlorophyll_copernicus", "sst_ostia", "sst_demo")
       VOYAGE_SOURCES = ("openvdm", "fixed", "command", "date")
      ```

      If the product has settings of its own (a radius, a number of days), also add them to `PRODUCT_KEYS` in the same file, for
      example `"sst_demo": ("box_deg",)`, and to the "Options" table in `docs/products.md`. Without that, a user who writes the
      setting gets `- products.sst_demo.box_deg is not a known setting (known: enabled)`. (`sst_demo` has none.)

   b. `registry.py`: the function (`PRODUCTS`), where its CSV files go (`FILES`), and a paragraph for the README file the tool
      writes in the voyage folder (`DOCS`), and the line of thanks the provider asks for (`ATTRIBUTION`: one sentence, written once in the README
      even when several products share it, and only for the products that are switched on).

      ```diff
      --- a/src/free_underway_data/registry.py
      +++ b/src/free_underway_data/registry.py
      @@ -2,3 +2,3 @@
       
      -from .sources import argo, bremen, coastwatch, copernicus, osmc
      +from .sources import argo, bremen, coastwatch, copernicus, osmc, sst_demo
       from .config import PRODUCT_NAMES
      @@ -20,2 +20,3 @@
           'drifters': ('noaa_osmc/drifters', 'drifters_nearby'),
      +    'sst_demo': ('example_erddap/sst_demo', 'sst_demo'),
       }
      @@ -84,2 +85,5 @@
       """,
      +    'sst_demo': """  example_erddap/sst_demo/                     A made-up example product: sea surface temperature (daily) at the ship cell, from
      +                           a made-up ERDDAP server. It exists only to show how a product is added.
      +""",
       }
      @@ -108,2 +112,3 @@
           'sst_ostia': _COPERNICUS,
      +    'sst_demo': "Example sea surface temperature: a made-up example server.",
       }
      @@ -144,2 +149,3 @@
           "sst_ostia": copernicus.fetch_sst_ostia,
      +    "sst_demo": sst_demo.fetch_sst_demo,
       }
      ```

      A product that needs an account is also added to `NEEDS_ACCOUNT` (the set below `PRODUCTS`): `check` then tells the user when the
      account variables are not set. (Not exercised here; `sst_demo` needs none.)

   c. Run the suite. What fails depends on what you left out; the table in "If it goes wrong" lists every test and its message.
      With a and b and nothing else, the registration tests (`tests/test_registration.py`) now fail, because the product has no
      InfluxDB description, no NetCDF description and no address for `check` yet (steps 5 to 7), and one document test fails (the
      product is not in `docs/products.md` yet): step 8.

5. NetCDF. Add what the product's file holds to `src/free_underway_data/sinks/nc_specs.py`: the title, the CSV column with the valid
   time, and one line per variable: `(csv column, variable name, type, units, long_name, standard_name or None, valid_min,
   valid_max)`. Choose the `standard_name` from the CF table (<https://cfconventions.org/standard-names.html>), or `None` when no name fits.
   The valid range is a sanity bound written as an attribute. No value is removed from the file for being outside it, but a NetCDF reader that follows the valid-range rule (netCDF4-python does) shows such a value as missing, and `warn_out_of_range` reports it (see "NetCDF files" in `docs/products.md`), so choose a bound that real data cannot cross. Then add the product to the
   `COLUMNS` table of the CF-checker test, which runs `cfchecks` on a file built from your columns. A product with no description here
   gets no NetCDF file (a run says `netcdf ok: 0 file(s)` for it); `tests/test_registration.py::test_every_product_has_a_netcdf_description`
   fails with `sinks/nc_specs.py TRAJECTORY_SPECS has no entry (and not a profile or drifter product): ['sst_demo']`.

   ```diff
   --- a/src/free_underway_data/sinks/nc_specs.py
   +++ b/src/free_underway_data/sinks/nc_specs.py
   @@ -71,2 +71,9 @@ TRAJECTORY_SPECS = {
        },
   +    "sst_demo": {
   +        "title": "Demonstration sea surface temperature at the ship's position",
   +        "valid_time_col": "product_valid_time_utc",
   +        "vars": [
   +            ("sst_demo_degC", "sst", "f8", "degree_Celsius", "sea surface temperature, nearest cell", SST_NAME, -2.5, 40),
   +        ],
   +    },
        "waves": {
   --- a/tests/test_netcdf_cf.py
   +++ b/tests/test_netcdf_cf.py
   @@ -11,3 +11,3 @@ from free_underway_data import registry
    from free_underway_data.sinks import netcdf, nc_specs
   -from free_underway_data.sources import bremen, coastwatch, copernicus
   +from free_underway_data.sources import bremen, coastwatch, copernicus, sst_demo
    
   @@ -21,2 +21,3 @@ COLUMNS = {
        "sst_ostia": copernicus.SST_OSTIA_COLUMNS,
   +    "sst_demo": sst_demo.SST_DEMO_COLUMNS,
    }
   ```

   (A product that returns a list of observations instead of one row a run, like Argo or drifters, needs its own builder in
   `sinks/netcdf.py`; read `build_drifters` first.) Run `.venv/bin/pytest tests/test_netcdf_cf.py -q`. Expected: all pass, and the CF
   checker found 0 errors and 0 warnings in the file built for `sst_demo`. Without the `COLUMNS` line, this test
   fails with `test_every_trajectory_product_has_columns_in_this_test`.

6. InfluxDB. Describe the product's point in `SPEC` in `src/free_underway_data/sinks/influx.py`: the measurement name, the CSV column
   that holds the time, the tags, constant tags, and which columns are floats, integers and strings. A product with no entry here
   sends nothing to InfluxDB, with no message; `tests/test_registration.py::test_every_file_family_has_an_influx_description` fails
   with `sinks/influx.py SPEC has no entry for: ['sst_demo']` (it looks at every file family in `registry.FILES`, so it fails once
   step 4b is done and until this step is).

   ```diff
   --- a/src/free_underway_data/sinks/influx.py
   +++ b/src/free_underway_data/sinks/influx.py
   @@ -40,2 +40,4 @@ SPEC = {
                          ints=[], strings=['product_valid_time_utc']),
   +    'sst_demo': dict(measurement='sst_demo', time='ship_time_utc', tags=[], const={'dataset': 'demoSST'},
   +                     floats=SHIP + ['sst_demo_degC'], ints=['box_cells'], strings=['product_valid_time_utc']),
        'chlorophyll_noaa20': dict(measurement='chlorophyll_noaa20', time='ship_time_utc', tags=[],
   ```

7. The `check` command probes each product's server with a short request and prints `ok` or `unreachable`. Add the server's address to
   `SOURCE_URLS` in `src/free_underway_data/cli.py` (for an account-only product leave it out, as the Copernicus products do: it is
   then in `registry.NEEDS_ACCOUNT`). Without it `check` prints no line for the product, and
   `tests/test_registration.py::test_every_product_that_needs_no_account_is_probed_by_check` fails with
   `cli.SOURCE_URLS has no server address for: ['sst_demo']`.

   ```diff
   --- a/src/free_underway_data/cli.py
   +++ b/src/free_underway_data/cli.py
   @@ -23,2 +23,3 @@ SOURCE_URLS = {
        "argo_bgc": "https://erddap.ifremer.fr/erddap/", "drifters": "https://osmc.noaa.gov/erddap/",
   +    "sst_demo": "https://erddap.example.org/erddap/",
    }
   ```

   The made-up server of the example does not exist, so `check` would print `sst_demo: unreachable: ConnectionError`. For a real
   product it prints `sst_demo: ok`.

8. Write the documents. The test that checks them is `tests/test_docs.py`, which only requires the product's name in backticks in `docs/products.md`.
   The rest is by hand, and it is what a data officer reads:

   | File | What to add | A test checks it |
   |---|---|---|
   | `docs/products.md` | a row in the table at the top; the file in the layout listing; a section like the others (source, what is sampled, lag, files, a table of columns with units, "empty means"); the CF names in the NetCDF table; the option in the "Options" table | the name only |
   | `README.md` | a row in the products table, and "ten" in two sentences (`grep -n "ten" README.md docs/products.md`) | no |
   | `docs/terms.md` | the provider, where its terms are, how to cite it, in both tables | no |
   | `docs/sops/operate-and-monitor.md` | a row in "What normal looks like": the usual lag, whether it is often empty | no |
   | `examples/ship_with_openvdm.yaml` and `docs/adapters.md` | a commented line if a ship would turn the product on | the example configs must still load |
   | `CHANGELOG.md` | a line under "Added" | no |

   For the example, the three documents change like this (the section of `docs/products.md` is the model for a real product):

   ```diff
   --- a/docs/products.md
   +++ b/docs/products.md
   @@ -21,2 +21,3 @@ ship's position when the job ran. Every row says when the product is valid for (
    | `sst_ostia` | Sea surface temperature and sea ice fraction, OSTIA, Copernicus Marine | Yes |
   +| `sst_demo` | A made-up example product (sea surface temperature from a made-up server) | No |
    
   @@ -47,2 +48,3 @@ For a voyage called `MYVOYAGE01` and `output.folder` left at its default, the fi
        copernicus_marine/waves/waves_<date>.csv
   +    example_erddap/sst_demo/sst_demo_<date>.csv
        netcdf/<product>_MYVOYAGE01.nc              only when NetCDF output is on (see "NetCDF files" below)
   @@ -364,2 +366,18 @@ CF names in NetCDF: `sst` `sea_surface_foundation_temperature`, `sea_ice_fractio
    
   +## `sst_demo`
   +
   +- **Source:** a made-up ERDDAP server (`https://erddap.example.org/erddap`, dataset `demoSST`). It exists only to show how a product is added.
   +- **What is sampled:** the nearest cell to the ship in a box 0.1 degree on a side.
   +- **Files:** `example_erddap/sst_demo/sst_demo_<date>.csv`. One row per run.
   +
   +| Column | Unit | Meaning |
   +|---|---|---|
   +| `run_time_utc`, `ship_time_utc`, `ship_latitude`, `ship_longitude` | | as above |
   +| `product_valid_time_utc`, `product_age_days` | UTC, days | |
   +| `sst_demo_degC` | degrees Celsius | at the nearest cell. Empty when the cell has no value |
   +| `box_cells` | count | number of cells the server returned |
   +| `source` | text | `Example ERDDAP demoSST` |
   +
   +---
   +
    ## NetCDF files
   @@ -381,3 +399,3 @@ The files are checked with the CF checker in the tests (no errors, no warnings).
    
   -`sea_ice`, `sst_mur`, `chlorophyll_noaa20`, `sst_ostia`, `chlorophyll_copernicus`, `currents_sea_level`, `waves`. `featureType`
   +`sea_ice`, `sst_mur`, `chlorophyll_noaa20`, `sst_ostia`, `chlorophyll_copernicus`, `currents_sea_level`, `waves`, `sst_demo`. `featureType`
    is `trajectory`. The dimension `obs` has one entry per run. These variables are on `obs`: `time` (the ship time of that run),
   @@ -406,2 +424,3 @@ variables:
    | | `mean_wave_direction_from_deg` | `mean_wave_direction_from` | `sea_surface_wave_from_direction` |
   +| `sst_demo` | `sst_demo_degC` | `sst` | `sea_surface_foundation_temperature` |
    
   ```

   ```diff
   --- a/README.md
   +++ b/README.md
   @@ -28,2 +28,3 @@ Nothing is interpolated or filled in.
    | `sst_ostia` | Sea surface temperature, OSTIA (Copernicus Marine) | Yes, free |
   +| `sst_demo` | A made-up example product | No |
    
   --- a/docs/terms.md
   +++ b/docs/terms.md
   @@ -28,2 +28,3 @@ substitute for reading the terms.
    | `argo`, `argo_bgc` | International Argo Program, through the Ifremer ERDDAP | `https://argo.ucsd.edu/data/acknowledging-argo/` |
   +| `sst_demo` | A made-up example (no real provider) | none: the product is fictional |
    | `drifters` | NOAA Observing System Monitoring Center (OSMC) | `https://osmc.noaa.gov/erddap/` (the dataset `OSMC_flattened`: its `license` attribute) |
   ```

   After editing, `.venv/bin/pytest tests/test_docs.py tests/test_sops.py -q` must pass (the command line examples you write are
   parsed by the real parser).

9. Add the tests of what the product does. That the product is registered in the InfluxDB description, the NetCDF description and the
   `check` probe (steps 5 to 7) is already checked for every product by `tests/test_registration.py`: it fails by itself, with the
   name of the missing place, so you do not write a test for that. What it cannot check is what the product *does* once registered.
   The example has four tests for that (the product's own settings are checked, a row becomes an InfluxDB point, the NetCDF file
   builds, a whole run from the command line works). They are optional but worth keeping for a real product. They cannot pass before
   the registration, so they are kept in a file that `pytest` does not collect from `examples/`:

   ```bash
   cp examples/add_a_source/registered_check_to_copy.py tests/test_sst_demo_registered.py
   .venv/bin/pytest tests/test_sst_demo_registered.py -q
   ```

   ```
   ....                                                                     [100%]
   4 passed in 0.20s
   ```

   ```python
   def test_the_influx_description_turns_the_row_into_a_point():
       sub, row = one_row()
       line = influx.line_for_row(sub, row, "V1")
       assert line and line.startswith("sst_demo,voyage=V1,dataset=demoSST ") and "sst_demo_degC=15.5" in line


   def test_the_netcdf_description_builds_a_file(tmp_path):
       netCDF4 = pytest.importorskip("netCDF4")
       (tmp_path / "V1").mkdir()
       folder = tmp_path / "V1" / "satellite_and_argo_data"
       runner.run(NOW, "V1", str(tmp_path), ["sst_demo"], {}, net=StubNet(), position=lambda voyage_dir, now: POS)
       assert day_file(str(folder), "sst_demo", NOW).startswith(str(folder / "example_erddap" / "sst_demo"))
       out = netcdf.build_product(str(folder), "V1", "sst_demo", {})
       assert out and out.endswith("netcdf/sst_demo_V1.nc")
       with netCDF4.Dataset(out) as ds:
           assert ds.variables["sst"][0] == pytest.approx(15.5)
           assert ds.variables["sst"].standard_name == "sea_surface_foundation_temperature"
   ```

10. Record a real answer, so that a test runs your fetcher against what the real server really sends (a hand-written stub can be
    wrong in the same way as your fetcher is). First print the address the fetcher would ask for, using a stub that stops after printing it;
    this example uses the real MUR product, because `sst_demo`'s server does not exist:

    ```bash
    .venv/bin/python - <<'EOF'
    import datetime as dt
    from free_underway_data.sources.coastwatch import fetch_sst

    class ShowUrl:
        def get(self, url):
            print(url)
            raise SystemExit

    now = dt.datetime.now(dt.timezone.utc)
    fetch_sst(now, (now, -60.0, 140.0), ShowUrl())
    EOF
    ```

    ```
    https://coastwatch.pfeg.noaa.gov/erddap/griddap/jplMURSST41.csv?analysed_sst%5B(last)%5D%5B(-60.050):(-59.950)%5D%5B(139.950):(140.050)%5D,sea_ice_fraction%5B(last)%5D%5B(-60.050):(-59.950)%5D%5B(139.950):(140.050)%5D
    ```

    Save the answer under `tests/fixtures/` (keep it small: a few kilobytes at most; one point or one box) and read it in a test:

    ```bash
    mkdir -p tests/fixtures
    curl -s "<the address printed above>" -o tests/fixtures/mur_answer.csv
    head -n 3 tests/fixtures/mur_answer.csv
    ```

    ```
    time,latitude,longitude,analysed_sst,sea_ice_fraction
    UTC,degrees_north,degrees_east,degree_C,1
    2026-11-27T09:00:00Z,-60.05,139.95,0.2759999999999998,NaN
    ```

    <!-- illustration: not from the example files -->
    ```python
    import datetime as dt
    from pathlib import Path

    from free_underway_data.sources.coastwatch import SST_COLUMNS, fetch_sst

    NOW = dt.datetime(2026, 11, 29, 6, 30, tzinfo=dt.timezone.utc)
    POS = (NOW, -60.0, 140.0)


    class Answer:
        def __init__(self, text):
            self.text, self.content = text, text.encode()


    class RecordedNet:
        def get(self, url):
            return Answer((Path(__file__).parent / "fixtures" / "mur_answer.csv").read_text())


    def test_the_recorded_real_answer_gives_a_row():
        [(sub, columns, row)] = fetch_sst(NOW, POS, RecordedNet())
        assert sub == "sst_mur" and columns == SST_COLUMNS
        assert row["sst_degC"] != "" and row["product_valid_time_utc"] == "2026-11-27T09:00:00Z"
    ```

    Put this in `tests/test_recorded_answer.py` and run it:

    ```bash
    .venv/bin/pytest tests/test_recorded_answer.py -q
    ```

    ```
    .                                                                        [100%]
    1 passed in 0.12s
    ```

    The recording is data from a public server;
    keep it to the few rows a test needs, and check the provider's terms (`docs/terms.md`) allow a short extract in a test.
    **Not tested here for `sst_demo`**: there is no real server behind it.

11. Add the product to the weekly smoke test, `tests/smoke/test_live_sources.py`. It calls the real server once, at (60 S, 140 E), and
    passes when the call returns without a `ProductError` and the row has every column. An empty value is a pass (cloud is normal);
    only an error or a missing column fails. A product that needs an account goes with the four Copernicus tests (decorated with
    `@needs_copernicus`, skipped without an account).

    ```diff
    --- a/tests/smoke/test_live_sources.py
    +++ b/tests/smoke/test_live_sources.py
    @@ -12,3 +12,3 @@ from free_underway_data.errors import ProductError
     from free_underway_data.net import Net
    -from free_underway_data.sources import argo, bremen, coastwatch, copernicus, osmc
    +from free_underway_data.sources import argo, bremen, coastwatch, copernicus, osmc, sst_demo
     
    @@ -65,2 +65,8 @@ def test_chlorophyll_noaa20():
     
    +def test_sst_demo():
    +    t = now()
    +    row = check_rows(sst_demo.fetch_sst_demo(t, fix(*SOUTH, t), Net()), "sst_demo", sst_demo.SST_DEMO_COLUMNS)
    +    assert row["product_valid_time_utc"]
    +
    +
     @pytest.mark.parametrize("where", [SOUTH, NORTH])
    ```

    ```bash
    .venv/bin/pytest -m network tests/smoke -k "sst_demo or sst_mur" -q
    ```

    ```
    .F                                                                       [100%]
    E   free_underway_data.errors.ProductError: erddap.example.org: ConnectionError: HTTPSConnectionPool(host='erddap.example.org', port=443): Max retries exceeded with url: /erddap/griddap/demoSST.csv?sst...
    FAILED tests/smoke/test_live_sources.py::test_sst_demo - free_underway_data.errors.ProductError: erddap.example.org: ...
    1 failed, 1 passed, 12 deselected in 4.12s
    ```

    This is the right result for the example: the real product (`sst_mur`) passes and the made-up one fails because its server does not
    exist. For a real product, this must pass before you ask for a review. The weekly workflow
    (`.github/workflows/smoke.yml`) runs the same file and opens an issue when a source changes shape.

12. Run everything.

    ```bash
    .venv/bin/pytest -q
    LEGACY_SIDECAR_DIR=<folder holding satellite_and_argo_sidecars.py> .venv/bin/pytest tests/golden -q
    ```

    ```
    ........................................................................ [ 93%]
    ...
    375 passed, 11 skipped, 14 deselected in 58.88s
    ...........                                                              [100%]
    11 passed in 1.41s
    ```

    The golden tests compare the CSV of the existing products with the script this tool grew out of; a new product is not in them, and
    they must still pass. Then build and check a real NetCDF file for the new product by hand. With a real product and a copy of the
    fake ship (`examples/fake_ship`, with the product added to its `products:`):

    ```bash
    .venv/bin/free-underway-data run --config config.yaml
    .venv/bin/cfchecks -v 1.8 out/FAKE01/satellite_and_argo_data/netcdf/<product>_FAKE01.nc
    ```

    ```
    ERRORS detected: 0
    WARNINGS given: 0
    INFORMATION messages: 2
    ```

    Errors and warnings must be 0 ([docs/development.md](../development.md) explains the information messages). For `sst_demo` the
    CF check ran on a file built from the example columns (step 5); a run needs a real server.

13. Add the changelog line, open the pull request and tick the checklist in `CONTRIBUTING.md`. Do not merge the made-up
    `sst_demo` product into the real tool. A real product gets: the new files, the small edits in steps 4 to 8, the smoke test entry and a recorded answer.

## How to check it worked

- [ ] `.venv/bin/pytest -q` passes, including `tests/test_registration.py`, `tests/test_<product>.py`, the CF checker for the new product and the document tests.
- [ ] `grep -rn "<product>" src docs README.md tests` finds the product in every place the table in "If it goes wrong" lists.
- [ ] The smoke test for the product passes against the real server (`pytest -m network tests/smoke -k <product>`).
- [ ] A real run with the product turned on gives `<product> ok: 1 row(s)`, a CSV in the expected folder, a NetCDF file the CF checker accepts (0 errors, 0 warnings), and, if InfluxDB is on, points.
- [ ] An empty value in the source comes out as an empty field, not a zero (the test of step 2).
- [ ] The golden tests still pass.
- [ ] The terms of the source are in `docs/terms.md` and the attribution is in `registry.ATTRIBUTION` (it goes into the README file the tool writes, only when the product is on).

## If it goes wrong

The registration places and what notices a missing one. This list was made by registering `sst_demo`, then leaving each place out in
turn and running the whole suite (with the test file of step 2 present, and without the optional file of step 9):

| Left out | Existing test that fails | Note |
|---|---|---|
| The name in `PRODUCT_NAMES` (`config.py`) | `tests/test_config.py::test_the_registry_names_match_the_config_names`, `tests/test_writer.py::test_every_product_has_a_readme_paragraph`, `tests/test_registration.py::test_the_netcdf_descriptions_name_only_known_products` | Without it the product is also refused under `products:` as unknown. |
| The function in `registry.PRODUCTS` | `tests/test_config.py::test_the_registry_names_match_the_config_names` | The two lists must have the same names in the same order. |
| The files in `registry.FILES` | `tests/test_writer.py::test_every_product_has_a_file_layout`, `tests/test_netcdf_cf.py::test_cf_checker_finds_no_errors_or_warnings[sst_demo]` | Without it the CSV would go to a folder named after the product, with no source folder. |
| The sentence in `registry.ATTRIBUTION` | `tests/test_writer.py::test_every_product_has_an_attribution` | Without it the README file would not credit the provider. |
| The paragraph in `registry.DOCS` | `tests/test_writer.py::test_every_product_has_a_readme_paragraph`, and any test that runs the runner with the product (`KeyError: 'sst_demo'` while writing the README file) | A real run would stop with that error. |
| The product in `docs/products.md` (its name in backticks) | `tests/test_docs.py::test_every_product_is_described_in_products_md` | Only the name is checked. The rest of that page is by hand. |
| The description in `nc_specs.TRAJECTORY_SPECS` | `tests/test_registration.py::test_every_product_has_a_netcdf_description` (message: `sinks/nc_specs.py TRAJECTORY_SPECS has no entry (and not a profile or drifter product): ['sst_demo']`); also `tests/test_netcdf_cf.py::test_every_trajectory_product_has_columns_in_this_test` and `test_cf_checker_finds_no_errors_or_warnings[sst_demo]` when the product is in `COLUMNS` of that file | Argo, Argo BGC and drifters are the only products allowed to have no entry: they are built by their own builders. A run without the entry says `netcdf ok: 0 file(s)` for the product. |
| The product in `COLUMNS` of `tests/test_netcdf_cf.py` | `tests/test_netcdf_cf.py::test_every_trajectory_product_has_columns_in_this_test` | Only when `nc_specs` has it. |
| The description in `influx.SPEC` | `tests/test_registration.py::test_every_file_family_has_an_influx_description` (message: `sinks/influx.py SPEC has no entry for: ['sst_demo']`) | `line_for_row` returns nothing for an unknown product: no points, no message, so this test is the only warning. It looks at every file family in `registry.FILES`. |
| The address in `cli.SOURCE_URLS` | `tests/test_registration.py::test_every_product_that_needs_no_account_is_probed_by_check` (message: `cli.SOURCE_URLS has no server address for: ['sst_demo']`) | `check` prints no line for the product. A product that needs an account (`registry.NEEDS_ACCOUNT`) is not asked for an address. |
| The row in the README table, `docs/terms.md`, `docs/sops/operate-and-monitor.md`, `CHANGELOG.md` | **none** | Check them by hand (step 8). |
| The entry in `tests/smoke/test_live_sources.py` | **none** | The smoke tests are not part of an ordinary run. |
| `NEEDS_ACCOUNT`, `PRODUCT_KEYS` | not exercised for `sst_demo` | A product that needs an account and is not in `NEEDS_ACCOUNT` gets no warning from `check` when the account is not set, **and** the registration test above then asks for an address in `SOURCE_URLS`. A setting that is not in `PRODUCT_KEYS` is refused as unknown (the optional test of step 9 shows the message). |

| What you see | What to do | Where to look |
|---|---|---|
| `ModuleNotFoundError` for the fetcher | The file is not in `src/free_underway_data/sources/`, or `registry.py` imports a different name. | `registry.py`, the first line |
| The product appears in `check` and `run` but the summary says `error: units are ...` | The source changed a unit or a name, or your stub differs from the real answer. Save a real answer (step 10) and compare. | the saved answer, the fetcher |
| `error: <host>: ConnectionError` or `HTTP 404` | The address is wrong, or the source has no data for that place (ERDDAP answers 404 for a query with no rows). Decide whether "no data" is a normal answer (return an empty row) or a problem (raise). | `net.py` `Net.get`, the real server's own web page |
| NetCDF says `ok: 0 file(s)` for the product though the CSV has rows | The product has no entry in `nc_specs.TRAJECTORY_SPECS`. The test suite says so: `test_every_product_has_a_netcdf_description` in `tests/test_registration.py`. | `sinks/nc_specs.py` |
| InfluxDB gets no points for the product | The product has no entry in `influx.SPEC`. The test suite says so: `test_every_file_family_has_an_influx_description` in `tests/test_registration.py`. | `sinks/influx.py` |
| `check` prints no line for the product | The product has no address in `cli.SOURCE_URLS`. The test suite says so: `test_every_product_that_needs_no_account_is_probed_by_check` in `tests/test_registration.py`. | `cli.py` |
| `FileNotFoundError` in your test for the CSV path | You hard-coded a folder. Use `writer.day_file(folder, product, now)`: it uses `registry.FILES`, so it is right before and after registration. | `writer.py` |
| After a new voyage starts, the product lists the same items again as new | A new `state` key is not reset when the voyage changes. The runner empties the three lists it knows (`argo_seen`, `argo_bgc_seen`, `drifter_seen`, in `runner.run`). Add yours there. | `runner.py` |
| The CF checker reports an error for the new file | Usually a `standard_name` it does not accept. Set it to `None` and keep `long_name` and `units`, with a comment saying why; see `docs/source-cf-names.md`. | `docs/development.md`, `sinks/nc_specs.py` |
| A document test fails with a name you did not expect | `tests/test_docs.py` wants the product's name in backticks in `docs/products.md`; `tests/test_sops.py` parses every `free-underway-data` command in the documents. | the message |
| You are not sure the product is complete | Run the grep in "How to check it worked" and read it against the table above. | |
