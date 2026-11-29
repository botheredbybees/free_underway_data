# Standard operating procedures (SOPs)

An SOP is a numbered checklist for one job. Each one says who does it, how long it takes, what you need first, the exact
commands (with the output you should see), how to check that it worked, and what to do if it did not. You do not need to
know Python or how the data sources work. Read the whole SOP once, then do the steps in order.

Where a step could not be run while the SOPs were written, the SOP says **not tested here** and shows how you can test it
yourself. Everything else was run on a real computer against the real data servers (or, where the SOP says so, against a
stand-in server on the same computer).

## The SOPs for a ship's data officer

| SOP | Who | When |
|---|---|---|
| [Install](install.md) | Data officer | A new ship or a new computer: install, configure, test, start the schedule |
| [Update](update.md) | Data officer | A new release is out, or you were asked to move to a named version |
| [Roll back and uninstall](rollback-and-uninstall.md) | Data officer | An update went wrong, or the tool is to be stopped and removed |
| [Integrate with the ship's systems](integrate-with-ship-systems.md) | Data officer | Choosing where the voyage name and the position come from; getting the files into the ship's own services |
| [Send the outputs ashore](send-outputs-ashore.md) | Data officer | Copying the finished files to shore storage, during and after a voyage |
| [Operate and monitor](operate-and-monitor.md) | Data officer | The daily and weekly look: is it running, is the data normal |
| [Voyage start and end](voyage-start-and-end.md) | Data officer | A voyage begins or ends (new folder, new ID, final rebuild, archive) |
| [Troubleshoot](troubleshoot.md) | Data officer | Something stopped, looks wrong, or printed an error |
| [Credentials](credentials.md) | Data officer | Creating, storing, changing or revoking the Copernicus account and the InfluxDB token |
| [Recover and rebuild](recover-and-rebuild.md) | Data officer | A file, the state file or an InfluxDB bucket was lost or damaged |
| [History: files for past voyages](history-past-voyages.md) | Data officer | A voyage was over before the tool was installed: make its files afterwards from a track file |
| [Publish derived data](publish-derived-data.md) | Data officer | Before anything made from these files leaves the ship or your institution |

## The SOPs for a maintainer

These are for the people who change the program itself. They assume you can read and write Python, and they are followed
in a copy of the repository, not on a ship. Read [CONTRIBUTING](../../CONTRIBUTING.md) first.

| SOP | Who | When |
|---|---|---|
| [Add a source](add-a-source.md) | Maintainer | A new data product (a free public source with a value at the ship's position) is to be added; it adds a made-up product end to end and lists every place a product must be registered |
| [Add an output](add-an-output.md) | Maintainer | The rows or the CSV files are to be delivered somewhere new (another file format, a database, a service); it adds a small `jsonl` output end to end |
| [Release](release.md) | Maintainer | `main` holds changes that data officers should have: version, changelog, tests, package, tag, announcement |

## Which SOP do I need?

- **New ship, nothing installed yet:** [Install](install.md), then [Integrate with the ship's systems](integrate-with-ship-systems.md)
  if the voyage name or the position come from a service you have not configured, then [Send the outputs ashore](send-outputs-ashore.md).
- **Something stopped or looks wrong:** [Troubleshoot](troubleshoot.md). Run `free-underway-data check --config <your file>` first.
- **A new voyage starts or ends:** [Voyage start and end](voyage-start-and-end.md).
- **A new version is available:** [Update](update.md). If it goes badly: [Roll back and uninstall](rollback-and-uninstall.md).
- **A file or the state file is gone or damaged:** [Recover and rebuild](recover-and-rebuild.md).
- **Someone wants to use the data in a paper, a web page or a shared data set:** [Publish derived data](publish-derived-data.md).
- **A password or token was typed somewhere it should not be, or has to be changed:** [Credentials](credentials.md).
- **Just checking it is healthy:** [Operate and monitor](operate-and-monitor.md).
- **I want to add a new data product to the tool:** [Add a source](add-a-source.md).
- **I want the tool to write its rows to a new kind of file or service:** [Add an output](add-an-output.md).
- **I am making a new version of the tool:** [Release](release.md). What changed in each version is in [the changelog](../../CHANGELOG.md).

## The template every SOP follows

Every SOP starts with a title, then two lines (`Who:` and `Time:`), then these six headings, always in this order:

```
# SOP: <what it does>

Who: <the role that does it>
Time: <how long it takes>

## Purpose
## When to use it
## Before you start
## Steps
## How to check it worked
## If it goes wrong
```

- **Purpose:** one or two sentences: what you get at the end.
- **When to use it:** the situations this SOP is for, and the ones it is not for (with a link to the right SOP).
- **Before you start:** what you must have: access, files, information. A "Choose" table where a decision is needed.
- **Steps:** numbered, one action per step. The command is in a grey block; the output you should see is in the plain block under it.
  Long output is shortened with `...`.
- **How to check it worked:** a short list you can tick off.
- **If it goes wrong:** the symptom, then what to do, then where to look. The three places to look are always the same:
  the log file (`~/free_underway_data.log` in these SOPs), the `status` block in the state file (see
  [Operate and monitor](operate-and-monitor.md)), and `free-underway-data check --config <your file>`.

## Names used in the examples

| In the SOPs | Meaning | Change it to |
|---|---|---|
| `RV Example`, `ship-pc` | The ship and the computer the tool runs on | Your ship and computer |
| `~/fud-venv` | The private Python environment the tool is installed in | Where you made it |
| `~/free_underway_data.yaml` | The configuration file | Where you keep yours |
| `~/free_underway_data.log` | The log of the scheduled runs | Where you keep yours |
| `/data/voyages/MYVOYAGE01` | The folder of one voyage (`output.root` plus the voyage ID) | Your root and voyage |
| `~/.free_underway_data.env` | The file that holds the account password and the InfluxDB token | Where you keep yours |
| `~/.local/state/free_underway_data/state.json` | The state file (`state_file` in the configuration) | Your setting |

The program and its settings are described in `README.md`, [the quick start](../quickstart.md), [the adapters](../adapters.md)
and [the products](../products.md). The SOPs link to those pages instead of repeating them.
