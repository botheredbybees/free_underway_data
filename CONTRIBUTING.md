# Contributing

Thank you for helping. This page says how to set up, how to test, what the rules for a change are, and what to check before you
ask for a review. It is short on purpose; the longer how-tos are in the maintainer SOPs.

## Set up

You need Python 3.10 or newer and [`uv`](https://docs.astral.sh/uv/) (plain `python3 -m venv` and `pip` also work). The tests run on 3.10 to 3.13 on GitHub; if you change anything that touches numpy, NetCDF or text handling, run them on 3.10 and on the newest version you have, not only your everyday one (the 3.10 NetCDF failure in 0.1.1 was found only that way). From the folder that
holds `pyproject.toml`:

```
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -e '.[dev,cf]'
```

`dev` brings pytest and the libraries the tests need, and `cf` brings the CF checker. [docs/development.md](docs/development.md)
has the same steps and what to expect.

## Run the tests

```
.venv/bin/pytest -q
```

This runs the unit tests, the tests of the documents (every `free-underway-data` command written in the docs must be accepted
by the real command line, every link must resolve, every SOP must follow the template), the registration tests (a product missing
from the InfluxDB descriptions, the NetCDF descriptions or the addresses `check` probes fails the suite and is named) and the two worked examples in
`examples/`. It needs no internet and no account. Three more suites are run on request:

| Suite | Command | When |
|---|---|---|
| Golden tests: the CSV output must be byte for byte what the script this tool grew out of writes | `.venv/bin/pytest tests/golden -q` | Part of the ordinary run. The script is kept, frozen, in `tests/golden/legacy/`; do not edit it to follow your change. |
| Smoke tests: every source called once, for real | `.venv/bin/pytest -m network tests/smoke -q` | After a change to a source, and before a release. Needs the internet. The four Copernicus tests need `COPERNICUSMARINE_SERVICE_USERNAME` and `COPERNICUSMARINE_SERVICE_PASSWORD` and are skipped without them. |
| CF check of the NetCDF files | `.venv/bin/pytest tests/test_netcdf_cf.py -q` | After a change to the NetCDF output. It is part of the ordinary run when `cfchecker` is installed (the `cf` extra). To check a file by hand: `.venv/bin/cfchecks -v 1.8 <file.nc>` (0 errors and 0 warnings are required). |

## The rules for a change

1. **Tests first.** Write the test, watch it fail for the right reason, then write the change. A fix for a bug starts with a test
   that shows the bug.
2. **Do not change what an output file looks like by accident.** The CSV column names, their order and their values, the file
   names and the folder layout are what other people's scripts read. A deliberate change needs the golden tests brought up to date,
   a line under "Changed" in [CHANGELOG.md](CHANGELOG.md), and a note in [docs/sops/update.md](docs/sops/update.md) when a
   data officer has to do something.
3. **An unknown or removed setting is an error.** A new setting in the configuration file has to be added to the list of known
   settings in `src/free_underway_data/config.py`, or every configuration that uses it is refused.
4. **No data in the repository.** No downloaded files, no recorded answers beyond the few kilobytes a test needs, no output
   files, no passwords, tokens or account names. Credentials are read from the environment and never written in a file or a message.
5. **No private references.** No ticket numbers, no names of internal systems or computers and no internal addresses. No staff or team
   e-mail addresses at the organisation's domain, and no account names on its private systems. Ship names, voyage IDs, the
   data centre's name and its public data portal are public and welcome where they give a result its provenance.
   `tests/test_scrub.py` fails when it finds one.
6. **The documents are part of the change.** If a change shows up for a user (a product, a column, a setting, a message), change
   the document that describes it in the same pull request. The tests that check the documents will tell you about most of what you forget, not all.
7. **Keep it small.** One change in one pull request, written the plainest way that works.

## Propose a new data source

Open an issue first. Say which source it is (it must be public and free; an account is acceptable only if the account is free), what its terms of use
say, what value you want at the ship's position, and how often it updates.
Then follow [docs/sops/add-a-source.md](docs/sops/add-a-source.md), which adds a made-up product end to end and lists every
place a new product has to be registered. A new output (a new kind of file or service the rows are sent to) is
[docs/sops/add-an-output.md](docs/sops/add-an-output.md). Releases are made by the maintainers
([docs/sops/release.md](docs/sops/release.md)).

## Pull request checklist

Copy this into the description and tick it.

```
- [ ] The tests I wrote failed before the change and pass now
- [ ] `.venv/bin/pytest -q` passes (all of it, including the document tests and the examples)
- [ ] For a source: the smoke test entry is added and passes (`pytest -m network tests/smoke -k <product>`)
- [ ] For a NetCDF change: the CF checker gives 0 errors and 0 warnings
- [ ] Output file layouts are unchanged, or the golden tests, CHANGELOG.md ("Changed") and docs/sops/update.md are updated
- [ ] The documents that describe the change are changed (README, docs/, SOPs)
- [ ] CHANGELOG.md has a line for the change (under "Unreleased" at the top of the file when no release is being made)
- [ ] No data, credentials, ticket numbers, internal names or internal addresses in anything I added
```
