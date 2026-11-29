# SOP: Update free_underway_data to a named version

Who: Data officer
Time: 20 minutes, plus a look at the next scheduled run (up to three hours later)

## Purpose

Move an installed tool to a named release, with the old version one command away if the new one misbehaves.

## When to use it

- A new release has been announced and you were asked to move to it.
- You were asked to move to a particular version (for example to get a fix).

Not for the first install ([Install](install.md)). Not for going back ([Roll back and uninstall](rollback-and-uninstall.md)).
Do not update during the last days of a voyage or while a problem is open, unless the update is the fix.

The rule that matters: **always update to a named release (a tag such as `v0.2.0`), never to "whatever is newest on the
main branch".** A named release was tested as a whole and can be named again to go back to it. A branch head changes under you.

## Before you start

You need:

- The name of the version to move to (`vX.Y.Z` in this SOP). It comes from whoever announced the release, or from the list of
  releases on the repository's web page.
- The file `CHANGELOG.md` in the repository (it is in the downloaded folder, and on the repository's web page). It lists, for every version,
  what changed and **whether any setting in your configuration file has to change**.
- Ten minutes when no scheduled run is due: runs start at 17 minutes past every third hour.

Choose how the tool was installed (step 1 tells you which you have):

| You have | How to tell | Update with |
|---|---|---|
| **pip install from the repository address** | `pip freeze` shows `free_underway_data @ git+https://...@<long hash>` | Step 6a |
| **pip install from a folder (a git checkout)** | `pip freeze` shows `free_underway_data @ file:///home/ops/free_underway_data` | Step 6b |
| **pip install from a package index** | `pip freeze` shows `free_underway_data==0.1.0` | Not available yet; not covered |

The version numbers in the sample output below (`0.0.1`, `0.0.2`) come from a throwaway copy of the repository made to test
this SOP, in which two tags were made on purpose. Yours will show the real numbers.

## Steps

1. Find out which kind of install you have, and which version.

   ```bash
   ~/fud-venv/bin/pip freeze | grep free_underway
   ~/fud-venv/bin/free-underway-data --version
   ```

   Pip install from an address:

   ```
   free_underway_data @ git+https://github.com/botheredbybees/free_underway_data@b40ebd5a4e8816935c3c167020bb22d90dc6986a
   0.0.1
   ```

   Pip install from a folder (the folder is named after `@ file://`; here it is `/home/ops/free_underway_data`):

   ```
   free_underway_data @ file:///home/ops/free_underway_data
   0.0.1
   ```

   Write the version down. It is what you go back to if the update fails.

2. Read `CHANGELOG.md` for every version between yours and the one you are moving to. Look for the words "configuration",
   "renamed", "removed" or "breaking". If a setting changed, you will edit your configuration file in step 5.

3. Keep copies of the two files an update might touch, and note what the last run said.

   ```bash
   cp ~/free_underway_data.yaml ~/free_underway_data.yaml.before-update
   cp ~/.local/state/free_underway_data/state.json ~/.local/state/free_underway_data/state.json.before-update
   tail -n 2 ~/free_underway_data.log
   ```

   The last lines should show `exit 0`. If the tool is already failing, fix that first ([Troubleshoot](troubleshoot.md)), so that you
   can tell afterwards whether the update broke anything.

4. Stop the schedule for a few minutes, so that no run starts while the program is half replaced. Open the table and put a `#`
   at the start of the `free-underway-data` line:

   ```bash
   crontab -e
   ```

   ```
   #17 */3 * * * /home/ops/run_free_underway_data.sh >> /home/ops/free_underway_data.log 2>&1
   ```

5. If `CHANGELOG.md` says a setting was renamed or removed, edit your configuration now. The tool lists unknown top-level keys, unknown
   products and a misspelled or removed setting inside a block (for example `output: {netcdff: true}` gives
   `- output.netcdff is not a known setting (known: folder, netcdf, influx, root)` and `argo: {raduis_km: 5}` gives
   `- products.argo.raduis_km is not a known setting (known: enabled, radius_km, days)`; exit 2, nothing runs). So run `check` with the new
   version before the next scheduled run and fix every line it lists; compare your file with `examples/ship_with_openvdm.yaml` from
   the new version whenever the changelog mentions a setting.

6. Install the new version.

   **6a. Pip install from the repository address:**

   ```bash
   ~/fud-venv/bin/pip install --upgrade "free_underway_data[all] @ git+https://github.com/botheredbybees/free_underway_data@vX.Y.Z"
   ```

   ```
   ...
         Successfully uninstalled free_underway_data-0.0.1
   Successfully installed free_underway_data-0.0.2
   ```

   For a minimal install take `[all]` out. For an environment made with `uv`, put `uv pip install --python ~/fud-venv/bin/python`
   in front instead of `~/fud-venv/bin/pip install`. The address form was tested against GitHub on 2026-11-29 (install of `v0.1.0`, no
   login needed) and, for upgrade and downgrade between two tags, against a stand-in git server.

   **6b. Pip install from a folder (a git checkout).** Go into the folder, fetch the list of releases, switch to the one you
   want and install it:

   ```bash
   cd ~/free_underway_data
   git fetch --tags
   git tag
   ```

   ```
   v0.0.1
   v0.0.2
   ```

   ```bash
   git checkout vX.Y.Z
   ~/fud-venv/bin/pip install ".[all]"
   ```

   ```
   HEAD is now at b168c78 version 0.0.2
   ...
   Successfully installed free_underway_data-0.0.2
   ```

   `git checkout` of a tag prints a long note about a "detached HEAD". That is expected: you are looking at a fixed release, not
   at a branch. Do **not** run `git pull` to update: that moves to the newest commit, not to a release. (`git fetch --tags` needs
   the computer to reach the repository; listing the tags with `git ls-remote --tags` was tested from a ship computer against GitHub on 2026-11-29; `git fetch --tags` itself was tested against a stand-in server.)

7. Check the new version and the setup.

   ```bash
   ~/fud-venv/bin/free-underway-data --version
   ~/fud-venv/bin/free-underway-data check --config ~/free_underway_data.yaml
   ```

   ```
   0.0.2
   free-underway-data check: voyage MYVOYAGE01, products sea_ice, sst_mur, chlorophyll_noaa20, argo, argo_bgc, drifters
     voyage folder /data/voyages/MYVOYAGE01: exists
     state file /home/ops/.local/state/free_underway_data/state.json: its folder is writable
     position: -60.1000, 140.2000 at 2026-11-29 06:41Z
     sea_ice: ok
     ...
   ```

   If `check` prints `configuration error:`, a setting changed: go back to step 5.

8. Fetch and print, writing nothing:

   ```bash
   ~/fud-venv/bin/free-underway-data run --config ~/free_underway_data.yaml --dry-run | tail -n 1
   ```

   ```
   free-underway-data MYVOYAGE01: sea_ice ok: 1 row(s); sst_mur ok: 1 row(s); chlorophyll_noaa20 ok: 1 row(s); argo ok: 0 row(s); argo_bgc ok: 0 row(s); drifters ok: 0 row(s); downloaded 10 KB (not counting the Copernicus tool)
   ```

9. Start the schedule again: `crontab -e` and take the `#` off the line. Check with `crontab -l`.

10. Watch the next scheduled run (up to three hours later):

    ```bash
    tail -n 3 ~/free_underway_data.log
    ```

    The new line should have a new time and `exit 0`. If something is different from before the update, go back to the
    version you wrote down in step 1 (see [Roll back and uninstall](rollback-and-uninstall.md)) and tell the maintainers what you saw.

## Updating Python, the dependencies or the Copernicus tool

| You want to | Do this |
|---|---|
| Refresh the packages the tool uses (the same release) | Repeat step 6 with the same version. `--upgrade` brings the packages up to date within what that release allows. |
| Update only the Copernicus Marine tool (it changes often) | `~/fud-venv/bin/pip install --upgrade copernicusmarine`, then `check`, then `run --dry-run`. **Not tested: upgrading that package** (the tool was run against the real Copernicus service with version 2.5.2 only); if a Copernicus product fails afterwards, go back with `~/fud-venv/bin/pip install "copernicusmarine==<the number you had>"` (write it down first with `pip freeze`). |
| Move to a newer Python | Do not change the old environment. Make a **new** one next to it (`~/fud-venv2`, see [Install](install.md), steps 2 to 4), test it with `check` and `run --dry-run`, then change the path in `~/run_free_underway_data.sh`. Keep the old environment until the next scheduled run has worked. |

## How to check it worked

- [ ] `--version` prints the number you meant to install.
- [ ] `check` ends with `ok` for every product and no `configuration error`.
- [ ] The first scheduled run after the update shows `exit 0` in the log.
- [ ] The `README.txt` and the CSV columns of a new day are what they were (the changelog says if a column changed).

## If it goes wrong

| What you see | What to do | Where to look |
|---|---|---|
| `ERROR: Package ... requires a different Python` | The new release needs a newer Python than the environment has. Use a new environment ([Install](install.md), step 2b), or stay on the old version. | the message |
| `configuration error:` after the update | A setting was renamed or removed. Read `CHANGELOG.md` for it; your copy before the update is `~/free_underway_data.yaml.before-update`. | the message, `CHANGELOG.md` |
| `check` is fine but the log shows `exit 1` on the next run | Something outside the update may have changed (a data server). Compare with the line before the update. If it is the update, roll back. | the log, `check` |
| Column names in the CSV changed and your own scripts broke | The changelog says when this is deliberate. Roll back, or change your scripts. Old files are not changed by an update. | `CHANGELOG.md` |
| `git checkout` says `error: pathspec 'vX.Y.Z' did not match` | The tag does not exist (typing error, or `git fetch --tags` did not run). Run `git tag` and read the list. | `git tag` |
| `git checkout` complains about local changes | Someone edited files in the folder. Do not discard them: save them (`git stash`) and ask. | `git status` |
| You are not sure the update worked | Roll back ([Roll back and uninstall](rollback-and-uninstall.md)); it takes two minutes and loses nothing. | |
