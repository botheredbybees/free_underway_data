# SOP: Before you publish anything made from these files

Who: Data officer (and whoever wants to publish; the data officer signs off)
Time: 30 minutes for a figure or a short report; a few hours for a data set

## Purpose

Make sure that anything built from the sidecar files (a figure, a table, a web page, a data set, a paper, a report) carries the right
attribution, respects each source's terms, says plainly what the numbers are, and does not republish files that belong to someone else.

## When to use it

- Before the CSV or NetCDF files, or anything computed from them, leave the ship, your institution, or the group that already has access.
- Before a figure or table from them goes into a paper, a report, a talk, a web page or a shared data portal.

It is **not** needed to copy the files to your own shore storage ([Send the outputs ashore](send-outputs-ashore.md)): but read
the warning there about who may publish from that storage.

## Before you start

You need:

- The list of products used (`products:` in the configuration, or the file names).
- [Terms of use and attribution](../terms.md), open. It has each provider's terms address and the attribution line to copy. It was
  read from the providers' own pages on 29 November 2026: terms change, so read the provider's current page again before you publish.
- The sentence "Do not describe a `sst_mur` value as the ship's sea surface temperature." in your head.

What the files are, in one table:

| The files are | The files are not |
|---|---|
| A satellite, model, Argo float or drifter value found for the ship's position at the time of the run | A ship measurement |
| A daily or coarser field, a day or more old (see `product_age_days`) | A value for the exact minute in the row |
| A copy of data that belong to their providers, under each provider's terms | The ship's or your institution's data to publish freely |
| A record with empty values for "no value" (cloud, ice, no pass) | Interpolated, filled in, or made complete |

Which products need an account, and whose account it is:

| Products | Account | What it means for publishing |
|---|---|---|
| `sea_ice`, `sst_mur`, `chlorophyll_noaa20`, `argo`, `argo_bgc`, `drifters` | None | The terms of each source apply (the table in `docs/terms.md`) |
| `currents_sea_level`, `waves`, `chlorophyll_copernicus`, `sst_ostia` | A free Copernicus Marine account, **personal to one person** | The data come under Copernicus Marine's terms and licence, which that person agreed to when registering. Publishing needs the person who holds the account to confirm that the terms allow it. Never publish the account details, and never share the account to publish |

The NetCDF files carry no licence and no acknowledgement text (checked on the files from the test run: their global attributes are the
title, a summary that says "These are not ship measurements", the institution, creator, platform, time and place coverage,
and a history line). So a NetCDF file sent on without an acknowledgement is missing the attribution the sources ask for. Add it.

## Steps

1. Write down what you intend to publish, in one sentence, and which products it uses.

2. List the sources that are really in the files you will use. Every row names its `source`. This prints each different one found
   in a voyage (tested):

   ```bash
   python3 -c "import csv,glob,sys; print(*sorted({r['source'] for f in glob.glob(sys.argv[1]+'/**/*.csv', recursive=True) for r in csv.DictReader(open(f)) if r.get('source')}), sep='\n')" /data/voyages/MYVOYAGE01/satellite_and_argo_data
   ```

   ```
   Argo GDAC via Ifremer ERDDAP ArgoFloats
   Bremen AMSR2 3.125 km v5.4
   NOAA CoastWatch ERDDAP jplMURSST41 (MUR v4.1)
   NOAA CoastWatch ERDDAP nesdisVHNnoaa20chlaDaily (VIIRS NOAA-20 NRT)
   ```

   Each line needs its attribution (step 4). (Drifter and Copernicus files have a `source` column too; Argo level files do not,
   but their profile files do.)

3. Read the current terms of each source: open the address in the "Terms and how to cite" column of [Terms of use](../terms.md).
   Look for three things: may it be redistributed, must it be attributed, and is there a licence name (for example CC0). If a source's page
   says something different from `docs/terms.md`, the source's page is right: tell the maintainers.

4. Copy the attribution line for each source from [Terms of use](../terms.md), "Attribution lines", into the place where the reader will
   see it: the figure caption, the data set description, a "Data sources" section, and the NetCDF files' `acknowledgement` attribute if
   you send the NetCDF files on. Some sources want more than a line:

   - Argo: also the DOI of the Argo data snapshot you used (see the address in `docs/terms.md`).
   - Copernicus Marine: also the DOI of the dataset you used.
   - University of Bremen: also the reference to the paper, and the data set DOI if you publish.

5. Say what the numbers are. In the title, the caption or the summary write words like: "Satellite sea surface temperature sampled at the
   ship's position (MUR, NOAA CoastWatch). Not a ship measurement." Never call a `sst_mur` value "SST at the ship" or "ship SST".

6. Keep the age and the source with the numbers. Do not drop `product_age_days`, `product_valid_time_utc` (or `product_valid_date`) or `source`
   from a published table. A reader needs them to see that a value is, for instance, 2 days old.

7. Keep the empty values empty. Do not fill them with zero or with the previous value, and do not interpolate. If you plot a gap, leave it.

8. Use the quality flags. For Argo: keep flags 1 and 2 (good, probably good), and prefer `D` (delayed mode, final) to `R` (real time) where you have
   the choice. Say so in the methods. Values flagged 3 or 4 are in the files because they are in the source, and are not recommended
   for use ([the products page](../products.md)). The drifters have no flags: only a range check and a jump check, and your own drifters
   cannot be told apart from the others in that feed.

9. **Do not publish the raw downloaded files.** The tool downloads provider files into its cache folder (`cache_dir`, by default
   `~/.cache/free_underway_data`: for example the sea ice map files) and, for the Copernicus products, its own tool downloads data.
   Those files belong to their providers and are redistributed by the providers. Publish only what the tool wrote into the voyage
   folder (the CSV and NetCDF files), with attribution, and point to the provider's own address for the originals.

10. Check what the shared folder contains before you send it: no cache, no account file, no state file, no configuration with
    a password in it.

    ```bash
    find /data/voyages/MYVOYAGE01/satellite_and_argo_data -type f | sed 's/[0-9-]\{10\}\.csv$/DATE.csv/' | sort | uniq -c
    ```

    ```
          2 /data/voyages/MYVOYAGE01/satellite_and_argo_data/argo/argo_profile_levels_nearby_DATE.csv
          2 /data/voyages/MYVOYAGE01/satellite_and_argo_data/argo/argo_profiles_nearby_DATE.csv
          2 /data/voyages/MYVOYAGE01/satellite_and_argo_data/bremen_amsr2/sea_ice/sea_ice_DATE.csv
          1 /data/voyages/MYVOYAGE01/satellite_and_argo_data/netcdf/argo_MYVOYAGE01.nc
    ...
          1 /data/voyages/MYVOYAGE01/satellite_and_argo_data/README.txt
    ```

    (The number is how many day files there are of that kind: here two days.)

    The list must contain only `README.txt`, day files (`DATE.csv`) and the `netcdf/` files. Anything else: find out what it is.

11. Ask the person who runs the place you will publish to, whether data under that path is published by them (see the warning in
    [Send the outputs ashore](send-outputs-ashore.md)). Never place these files in an open area by accident.

12. Go through the checklist below with a second person if you can, and keep a copy of it with the publication.

## Checklist

Copy this into your notes and tick each line.

- [ ] I know which products and which voyage the publication uses.
- [ ] I read each source's **current** terms (not only `docs/terms.md`).
- [ ] The attribution line of every source used is in the publication (and in the NetCDF `acknowledgement`, if NetCDF files go out).
- [ ] Where a DOI is asked for (Argo, Copernicus Marine, Bremen), it is there.
- [ ] The text says "not a ship measurement" and names the source and the product's age.
- [ ] `product_age_days`, the valid time and `source` are kept.
- [ ] Empty values are left empty; nothing was interpolated or filled.
- [ ] Argo flags used (1 and 2), and `D` preferred to `R`, and said in the methods.
- [ ] No cached or raw provider file, no account or token, no state file in what is published.
- [ ] If a Copernicus product is used: the person whose account it is has agreed.
- [ ] The place it will be published is the right one (public or internal, as intended).

## How to check it worked

- [ ] Every box above is ticked, or you know why not and have written why.
- [ ] A person who did not make the figure or table can say, from its caption alone, what the numbers are and where they come from.
- [ ] The folder you are about to send contains nothing but day files, `README.txt` and `netcdf/` files (step 10).

## If it goes wrong

| What you see | What to do | Where to look |
|---|---|---|
| A source's own page differs from `docs/terms.md` | Follow the source's page; tell the maintainers so the page can be corrected. | the source's page |
| You cannot find the terms for a source | Do not publish the data from that source until you can. Ask the shore team or the provider. | `docs/terms.md` table |
| Something was already published without attribution or as "ship data" | Tell the person who published it now: they can usually correct a web page or a data set quickly. Write a line in the handover notes. | the publication |
| A password or token is in what was published | [Credentials](credentials.md), "If a secret was exposed": change it first. | |
| A Copernicus-based product is wanted and the account holder is not available | Wait, or leave that product out. Do not use another person's account. | [Credentials](credentials.md) |
