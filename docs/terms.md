# Terms of use and attribution

## What this repository is, and is not

The tool and its documents hold **no data and redistribute none**. It is a program. When you run it, the program asks each data provider's
public server for values at your ship's position and writes the answers into files on your computer. The data belong to the
providers, and **each provider's own terms apply** to the files you make. The program's own licence (MIT, see `LICENSE`) covers
the code only. It does not cover the data.

**One exception: the test suite.** `tests/golden/responses/` (about 250 KB, kept below 300 KB by a test) holds a few small recorded
answers from public servers, replayed by the tests so that they run without the internet. They are used for nothing else and are not in
the installed package. They are the providers' data, under the providers' terms, with these acknowledgements:

- NOAA CoastWatch ERDDAP (MUR sea surface temperature `jplMURSST41` and VIIRS NOAA-20 chlorophyll): "Sea surface temperature: MUR, provided
  by JPL under support by the NASA MEaSUREs program, distributed by NOAA CoastWatch"; chlorophyll from NASA/NOAA VIIRS, distributed by NOAA
  NESDIS CoastWatch. Terms: <https://coastwatch.pfeg.noaa.gov/erddap/> and <https://coastwatch.noaa.gov/erddap/> (each dataset's `license` and
  `acknowledgement`).
- Argo (Ifremer ERDDAP, `ArgoFloats` and `ArgoFloats-synthetic-BGC`): "These data were collected and made freely available by the
  International Argo Program and the national programs that contribute to it." Terms: <https://argo.ucsd.edu/data/acknowledging-argo/>.
- NOAA Observing System Monitoring Center (OSMC, `OSMC_flattened`, drifting buoys): data produced by NOAA, released under CC0 1.0.
  Terms: <https://osmc.noaa.gov/erddap/> (the dataset's `license`).

The notes below were read from each provider's own pages and dataset descriptions on 29 November 2026. Terms change. Read the
provider's current terms before you publish, share outside your ship or institution, or sell anything made from these files.
This page is a guide, not legal advice.

**Do not publish a product made from these files (a data set, a figure in a paper, a web page) until you have checked each source's terms.**
The checks are short. The attribution lines are given below so that you can copy them.

The `README.txt` that the job writes in each voyage's output folder carries a short attribution paragraph too, for the products that were switched on when the file was written (it is written once: if you switch on another product later, delete `README.txt` and the next run writes a new one). It is not a
substitute for reading the terms.

## Where each product comes from

| Products | Provider | Terms and how to cite |
|---|---|---|
| `currents_sea_level`, `waves`, `chlorophyll_copernicus`, `sst_ostia` | Copernicus Marine Service | `https://marine.copernicus.eu/user-corner/service-commitments-and-licence` |
| `sea_ice` | University of Bremen, AMSR2 ASI sea ice concentration | `https://seaice.uni-bremen.de/sea-ice-concentration/amsre-amsr2/` ("How to cite") |
| `sst_mur` | NASA JPL MUR, through NOAA CoastWatch ERDDAP | `https://coastwatch.pfeg.noaa.gov/erddap/` (the dataset `jplMURSST41`: its `license` and `acknowledgement` attributes) |
| `chlorophyll_noaa20` | NOAA NESDIS CoastWatch, VIIRS NOAA-20 | `https://coastwatch.noaa.gov/erddap/` (the dataset `noaacwN20VIIRSchlaDaily`: its `license` attribute) |
| `argo`, `argo_bgc` | International Argo Program, through the Ifremer ERDDAP | `https://argo.ucsd.edu/data/acknowledging-argo/` |
| `drifters` | NOAA Observing System Monitoring Center (OSMC) | `https://osmc.noaa.gov/erddap/` (the dataset `OSMC_flattened`: its `license` attribute) |

Every ERDDAP server shows a dataset's `license` and `acknowledgement` in its "Info" page (`<server>/erddap/info/<dataset>/index.html`).

## Attribution lines

Use the line for each source whose data you use.

**Copernicus Marine** (`currents_sea_level`, `waves`, `chlorophyll_copernicus`, `sst_ostia`):

> Generated using E.U. Copernicus Marine Service Information; <the DOI of the dataset you used>

The DOI is on the dataset's page at `https://data.marine.copernicus.eu`. The dataset names this tool uses are in each row's `source` column.

**University of Bremen** (`sea_ice`), as the Bremen site asks:

> Sea ice concentration: University of Bremen, AMSR2 ASI algorithm, version 5.4 (Spreen, G., L. Kaleschke, and G. Heygster (2008), Sea ice remote sensing using AMSR-E 89 GHz channels, J. Geophys. Res., 113, C02S03, doi:10.1029/2005JC003384).

The Bremen page also lists the data set DOIs; use them if you publish.

**NOAA CoastWatch** (`sst_mur`, `chlorophyll_noaa20`):

> Sea surface temperature: MUR, provided by JPL under support by the NASA MEaSUREs program, distributed by NOAA CoastWatch.
> Chlorophyll-a: VIIRS NOAA-20 near-real-time ocean colour from NASA/NOAA (VIIRS), distributed by NOAA NESDIS CoastWatch.

The first sentence is the `acknowledgement` the MUR dataset gives for itself. The dataset says its data "may be used and redistributed for free but [are] not
intended for legal use, since [they] may contain inaccuracies". The VIIRS dataset's `license` points to NASA's data and
information policy. Read both on the ERDDAP Info pages.

**Argo** (`argo`, `argo_bgc`):

> These data were collected and made freely available by the International Argo Program and the national programs that contribute to it. (https://argo.ucsd.edu, https://www.ocean-ops.org). The Argo Program is part of the Global Ocean Observing System.

Argo also asks you to add the DOI of the Argo data snapshot you used. How to find it is on `https://argo.ucsd.edu/data/acknowledging-argo/`.

**NOAA OSMC** (`drifters`):

> Surface drifter data: NOAA Observing System Monitoring Center (OSMC), data from the Global Telecommunication System.

The OSMC dataset says its data "were produced by NOAA and are not subject to copyright protection in the United States" and are
released under CC0 1.0. A line of thanks is still good practice.

## The Copernicus Marine account

The four Copernicus products need an account. **The account is free and it is personal to you.** It is made in your name, with
your e-mail address, under Copernicus Marine's own terms. Do not use someone else's account, do not share yours, and do not put the
password into the configuration file, into a repository or onto a shared drive. The tool reads it from the file named by
`accounts.env_file`, which only you should be able to read (`chmod 600`), and never prints it. Several ships or people
need several accounts. Read Copernicus Marine's terms when you register.

## Data that are not ship measurements

Every file says so: each value is a satellite, model, Argo or drifter value found for the ship's position, with its age and
source. When you publish, say so too. Do not describe a `sst_mur` value as the ship's sea surface temperature.

## No warranty

The program and the data come as they are. The data providers state that their products may contain inaccuracies (see above). Use
the Argo quality flags (`docs/products.md`). The MIT licence of the program says the same about the code.
