# SOP: Make a release

Who: Maintainer (someone with the right to push to the repository and to create releases on it)
Time: 1 to 2 hours, most of it waiting for the test suites and the clean-machine check

## Purpose

Turn the current state of `main` into a named, numbered, tested version (`vX.Y.Z`) that a data officer can install, can go back to,
and can read about in `CHANGELOG.md` before moving to it.

## When to use it

- Changes that data officers should have are on `main` and the tests are green.
- A fix is wanted on a ship before the next planned release (a patch release).

Not for trying a change: use a branch and `CONTRIBUTING.md`. Not in the last days of a voyage unless the release is the fix.

## Before you start

You need:

- A clean copy of the repository on `main`, up to date, with the development environment ([docs/development.md](../development.md)).
- The right to push `main` and a tag, and (for step 14) to create a release on the repository's web site.
- The legacy script folder for the golden tests (`LEGACY_SIDECAR_DIR`), the internet for the smoke test and the clean-machine check, and
  optionally the two Copernicus account variables (the smoke test covers four more products with them).
- The CI result for `main`: the `tests` workflow must be green on the commit you are releasing.

Choose the new version number. The numbers are `MAJOR.MINOR.PATCH`. **The first release, 0.1.0, is already in the files and in `CHANGELOG.md`: skip steps 3 and 4 and
tag the commit you tested.** The rest of this SOP shows a release of 0.1.1 as the example (the numbers in the outputs are from a throwaway
copy in which 0.1.0 and then 0.1.1 were released).

| The release contains | Change | Example from 0.1.0 |
|---|---|---|
| Only fixes; nothing a data officer has to do | PATCH | 0.1.1 |
| A new product, a new output, a new optional setting; every old configuration still works and old files keep their layout | MINOR | 0.2.0 |
| A setting renamed or removed, a column renamed or reordered, a file or folder renamed, a changed meaning: **anything that can make a ship's configuration or someone's script stop working** | MAJOR once the tool is at 1.0; while it is at 0.x, MINOR | 0.2.0 (or 1.0.0) |

A breaking change must be written in `CHANGELOG.md` under **"Changed"** (what changed, and what a data officer must do), and in
[docs/sops/update.md](update.md) wherever an update step needs the extra action (for example "step 5: rename `x` to `y`"). Announce it
(step 15). If you are not sure whether a change breaks something, treat it as breaking.

## Steps

1. Make sure you start from a clean, current `main`, and that the tests on it are green on the CI.

   ```bash
   git switch main
   git pull --ff-only
   git status --short
   ```

   ```
   Already up to date.
   ```

   `git status --short` must print nothing. Anything it lists is not committed: commit or remove it first.

2. Find every place the version is written. The version is in more than one file, and a test only checks some of them. (The command leaves
   out this SOP, which mentions the number in its examples.)

   ```bash
   grep -rn "0\.1\.0" --include=*.py --include=*.toml --include=*.md . --exclude=release.md | grep -v "^./.venv\|^./docs/superpowers\|^./build" | cut -c1-120
   ```

   ```
   pyproject.toml:7:version = "0.1.0"
   CHANGELOG.md:9:## 0.1.0 - 2026-11-29
   docs/quickstart.md:81:Expected: `0.1.0` (or a later number). For the rest of this page, `free-underway-data` mea...
   docs/sops/install.md:118:   Successfully installed Pillow-13.0.0 PyYAML-6.0.4 ... free_underway_data-0.1.0 ... numpy-2.5.5 ...
   docs/sops/install.md:131:   0.1.0
   docs/sops/update.md:37:| **pip install from a package index** | `pip freeze` shows `free_underway_data==0.1.0` | Not available yet; not covered |
   tests/test_version.py:8:    assert free_underway_data.__version__ == "0.1.0"
   tests/test_version.py:14:    assert r.stdout.strip() == "0.1.0"
   examples/fake_ship/README.md:24:Expected: `0.1.0` (or a later version number). If you get `command not found`, the environment is...
   src/free_underway_data/__init__.py:1:__version__ = "0.1.0"
   ```

   What each one is:

   | Place | What to do |
   |---|---|
   | `pyproject.toml`, `version = "..."` | change it. This is the version the package is built with. |
   | `src/free_underway_data/__init__.py`, `__version__` | change it. This is what `--version` prints. |
   | `tests/test_version.py` (two places) | change both. They fail if the first two disagree with them. |
   | `CHANGELOG.md` | step 4 |
   | Sample output in the documents (`docs/sops/install.md`, `docs/quickstart.md`, `examples/fake_ship/README.md`, `docs/sops/update.md`) | a sample shows the version it was made with and says "or a later number"; change it only where the sample is meant to be exact |

   **A mismatch between `pyproject.toml` and `__init__.py` is not caught by any test** (tried: `pyproject.toml` set to 0.1.2 and
   `__init__.py` left at 0.1.1, and the version, document and configuration tests all passed). Step 10 checks it on the built package.

3. Change the version. For a patch release of 0.1.0 to 0.1.1:

   ```bash
   sed -i 's/^version = "0.1.0"/version = "0.1.1"/' pyproject.toml
   sed -i 's/^__version__ = "0.1.0"/__version__ = "0.1.1"/' src/free_underway_data/__init__.py
   sed -i 's/"0\.1\.0"/"0.1.1"/' tests/test_version.py
   git diff --stat
   ```

   ```
    pyproject.toml                     | 2 +-
    src/free_underway_data/__init__.py | 2 +-
    tests/test_version.py              | 4 ++--
    3 files changed, 4 insertions(+), 4 deletions(-)
   ```

   If you run the version tests now, they pass; the changelog test fails until step 4 is done:

   ```
   FAILED tests/test_sops.py::test_the_changelog_has_an_entry_for_the_current_version
   ```

4. Write the changelog entry. At the top of `CHANGELOG.md`, below the introduction, add `## 0.1.1 - <today's date>` (the format is
   `## X.Y.Z - YYYY-MM-DD`; the test looks for `## X.Y.Z`). List what changed under **Added**, **Changed** (breaking changes first, each
   with what to do), **Fixed** and **Known limitations** (anything still not tested or not working). Take each line from the pull
   requests since the last release (`git log --oneline v0.1.0..HEAD`), and write it for a data officer, not for a programmer. Every statement
   must be true: check it against the code or the SOP it names. A breaking change is also added to `docs/sops/update.md` (see above).

5. Run the whole suite. The version tests must pass with the new number, and the test that checks the changelog needs the entry
   from step 4.

   ```bash
   .venv/bin/pytest -q
   ```

   ```
   ........................................................................ [ 97%]
   .........                                                                [100%]
   358 passed, 11 skipped, 14 deselected in 60.56s (0:01:00)
   ```

6. Run the golden tests, which compare the CSV files with the script the tool grew out of. They must pass: a release must not change
   what the CSV files hold unless that is the point of the release (then the golden tests are brought up to date in their own commit before this one).

   ```bash
   LEGACY_SIDECAR_DIR=<folder holding satellite_and_argo_sidecars.py> .venv/bin/pytest tests/golden -q
   ```

   ```
   ...........                                                              [100%]
   11 passed in 1.41s
   ```

7. Run the smoke test against the real servers. It needs the internet. With the two Copernicus variables set it also covers the
   four Copernicus products; without them those four are skipped, and the changelog must say that the Copernicus products were not checked.

   ```bash
   .venv/bin/pytest -m network tests/smoke -q
   ```

   ```
   .........ssss                                                           [100%]
   9 passed, 4 skipped in 18.83s
   ```

   If a source fails, it is a source problem, not a release problem: read the message (an address changed, a column was renamed),
   and either fix it first (a new commit and a new run of steps 5 to 7) or write it under "Known limitations".

8. The clean-machine check: install the tool the way a data officer does, in a place where nothing of your development setup is
   visible, and follow the two walk-throughs in the documents literally. Do it **with the built package** (step 9) so that you also test the package, not the
   source tree. In short: a new empty folder as the home folder, a new environment (`uv venv --python 3.12`), install the wheel
   with its extras, switch the environment on only where the document says so, then run every command in `README.md`
   ("Try it in five minutes") and `examples/fake_ship/README.md` and compare each output with the document. Record the date and what you
   saw in `docs/development.md` ("Clean-machine check") if anything differs from the last time.

   Steps 9 and 10 show the commands for building and installing; do the walk-through between steps 10 and 11. The installed package holds
   the program only: take `examples/fake_ship` from your copy of the repository, as the walk-through says. In the check made when this SOP was
   written, `--version`, `check`, `run --dry-run`, `run` and `netcdf` all gave what the documents show (`netcdf ok: 4 file(s)`).

9. Commit the release, then build the package. `uv build` makes a wheel (the file `pip install` uses) and a source archive in `dist/`.
   (`python -m build` does the same if you have the `build` package.)

   ```bash
   git add pyproject.toml src/free_underway_data/__init__.py tests/test_version.py CHANGELOG.md
   git commit -m "Release 0.1.1"
   rm -rf dist
   uv build
   ls dist
   ```

   ```
   Building source distribution...
   ...
   Successfully built dist/free_underway_data-0.1.1.tar.gz
   Successfully built dist/free_underway_data-0.1.1-py3-none-any.whl
   free_underway_data-0.1.1-py3-none-any.whl
   free_underway_data-0.1.1.tar.gz
   ```

   The build is clean: it prints no warning. The licence is written the current way in `pyproject.toml` (`license = "MIT"` and
   `license-files = ["LICENSE"]`), and the wheel says so. Check it:

   ```bash
   unzip -p dist/free_underway_data-0.1.1-py3-none-any.whl '*/METADATA' | grep License
   ```

   ```
   License-Expression: MIT
   License-File: LICENSE
   ```

   If the build prints a warning, read it before you go on: a warning today can become a failure in a later version of the build tool.

   Look inside the wheel: it holds the program and nothing else (no tests, no examples, no data):

   ```bash
   unzip -l dist/free_underway_data-0.1.1-py3-none-any.whl | awk '{print $4}' | grep -v "^$" | sed -n 1,40p
   ```

   ```
   Name
   ----
   free_underway_data/__init__.py
   free_underway_data/__main__.py
   ...
   free_underway_data/sources/osmc.py
   free_underway_data-0.1.1.dist-info/licenses/LICENSE
   free_underway_data-0.1.1.dist-info/METADATA
   ...
   ```

   Any name that starts with `tests`, `examples` or `docs` in the list is a mistake: stop and find out why. (The source archive
   `.tar.gz` holds `src/`, `tests/test_*.py`, `README.md`, `LICENSE` and `pyproject.toml`, and **not** the rest of `tests/` (`conftest.py`, `fixtures/`,
   `golden/`), `docs/`, `examples/`, `CHANGELOG.md` or `CONTRIBUTING.md`, so its tests cannot run: someone who installs a built package gets the program, and the documents,
   the fake-ship example and the runnable tests are in the repository.)

10. Install the wheel in a fresh environment, the way a user does, and check the number it reports. This is the check that the version
    in `pyproject.toml` and the version in `__init__.py` agree:

    ```bash
    uv venv --python 3.12 /tmp/fud-release-check
    uv pip install --python /tmp/fud-release-check/bin/python "dist/free_underway_data-0.1.1-py3-none-any.whl[all]"
    /tmp/fud-release-check/bin/free-underway-data --version
    uv pip show --python /tmp/fud-release-check/bin/python free_underway_data | grep -i "^version"
    ```

    ```
    0.1.1
    Version: 0.1.1
    ```

    Both lines must be the number you meant. Then run the check of the clean-machine walk-through (step 8) from this environment. Finally remove the environment: `rm -rf /tmp/fud-release-check`.

11. Check the package's own description (it is what the package index shows) and the notes the release will carry.

    ```bash
    uvx twine check dist/*
    awk '/^## 0\.1\.1 /{p=1; next} /^## /{p=0} p' CHANGELOG.md > /tmp/release-notes.md
    wc -l /tmp/release-notes.md
    ```

    ```
    Checking dist/free_underway_data-0.1.1-py3-none-any.whl: PASSED
    Checking dist/free_underway_data-0.1.1.tar.gz: PASSED
    5 /tmp/release-notes.md
    ```

    The notes file holds the text of the new changelog entry, without its heading (`wc -l` printed `5` for the throwaway entry): read it. `uv publish --dry-run dist/*` also checks the files the way the package index will (it uploads nothing; it was run for
    0.1.0 and printed `Checking 2 files against https://upload.pypi.org/legacy/` and a line for each file).

12. Tag the release. An annotated tag (with a message) is the named point a data officer installs and goes back to.

    ```bash
    git tag -a v0.1.1 -m "free_underway_data 0.1.1"
    git tag -n
    git describe --tags
    ```

    ```
    v0.1.0          free_underway_data 0.1.0
    v0.1.1          free_underway_data 0.1.1
    v0.1.1
    ```

13. Test that a user can install from the tag, before anything is published. This command uses a path on this computer; once the release is
    on the web site, the same command with the repository's web address is what [Update](update.md) tells a data officer to run:

    ```bash
    uv venv --python 3.12 /tmp/fud-tag-check
    uv pip install --python /tmp/fud-tag-check/bin/python "free_underway_data @ git+file://$PWD@v0.1.1"
    /tmp/fud-tag-check/bin/free-underway-data --version
    rm -rf /tmp/fud-tag-check
    ```

    ```
    0.1.1
    ```

14. **Push, and create the release on the web site.** The branch and tag push was run for `v0.1.0` on 2026-11-29 and worked; the
    release page on the web site was not made then. Run the steps yourself and check the result as shown.

    ```bash
    git push origin main
    git push origin v0.1.1
    gh release create v0.1.1 dist/* --title "0.1.1" --notes-file /tmp/release-notes.md
    ```

    Expected: the release page lists the notes and the two files. A data officer can then run the command in [Update](update.md) with `@v0.1.1`.
    Check: `git ls-remote --tags origin` shows `refs/tags/v0.1.1`. If the push of `main` is refused (a branch rule), open a pull request
    for the release commit instead, merge it, and tag the merge commit.

    **Optional: publish on the Python Package Index (PyPI).** Not tested here, and not needed for [Update](update.md), which installs from the tag. Check
    that the name `free-underway-data` is free or is yours, try the upload first on the test index, then the real one:

    ```bash
    uv publish --publish-url https://test.pypi.org/legacy/ --token "$TEST_PYPI_TOKEN" dist/*
    uv publish --token "$PYPI_TOKEN" dist/*
    ```

    The token is created on the index's web site and is kept in an environment variable, never in a file in the repository. An upload
    cannot be taken back: a version number can be used once. After it, `pip install free_underway_data==0.1.1` in a fresh environment must work and print `0.1.1`.

15. Tell the data officers. A short message with: the version, what is new, **whether their configuration or scripts must change
    and how** (the "Changed" lines), the one command to update ([Update](update.md)) and the one to go back
    ([Roll back and uninstall](rollback-and-uninstall.md)). A breaking change is announced before it is released, not after.

## How to check it worked

- [ ] `git describe --tags` on `main` prints `vX.Y.Z` and `git show vX.Y.Z --stat` shows the release commit.
- [ ] `pyproject.toml`, `__init__.py` and `tests/test_version.py` say the same number, and `CHANGELOG.md` has `## X.Y.Z - <date>`.
- [ ] `.venv/bin/pytest -q`, the golden tests and the smoke test were run for this commit, and the results are recorded in the release notes (or the pull request).
- [ ] The "tests" workflow on GitHub is green for this commit on all four Python versions (3.10, 3.11, 3.12, 3.13). A run on your own computer covers one of them only.
- [ ] The wheel installed in a fresh environment prints the right `--version`, and holds no tests or examples.
- [ ] `uvx twine check dist/*` passes.
- [ ] The clean-machine walk-through gave the outputs the documents show.
- [ ] (After step 14) the release page exists, and `pip install "free_underway_data @ git+https://github.com/botheredbybees/free_underway_data@vX.Y.Z"` in a fresh environment prints the right number.

## If it goes wrong

| What you see | What to do | Where to look |
|---|---|---|
| `git pull --ff-only` refuses | Your `main` has commits that are not on the repository. Do not release from it. Find out what they are. | `git log origin/main..main` |
| `test_version.py` fails after step 3 | One of the two places in that file, or `__init__.py`, still has the old number. | `grep -rn "0\.1\.0" src tests` |
| `test_changelog_has_an_entry_for_the_current_version` fails | `CHANGELOG.md` has no `## X.Y.Z` heading for the number in `__init__.py` (step 4). | `CHANGELOG.md` |
| The golden tests fail | The CSV output changed. If that was not meant, find the change that did it (`git bisect`). If it was meant, it is a breaking change: bring the golden files up to date in a separate commit and write it under "Changed". | `tests/golden/README.txt` |
| A smoke test fails | See step 7. A source that is down is not a reason to hold a fix for something else, but write it under "Known limitations". | the test's message |
| `--version` prints the old number in step 10 | The wheel was built from a stale tree, or `__init__.py` was not changed. `rm -rf dist build` and build again. | `unzip -p dist/*.whl free_underway_data/__init__.py` |
| `uv pip show` and `--version` disagree | `pyproject.toml` and `__init__.py` disagree. Make them equal and build again. | step 2 |
| The wheel contains `tests/` or `examples/` | The package list in `pyproject.toml` (`[tool.setuptools.packages.find]`) picked up a folder it should not. | `pyproject.toml` |
| `twine check` fails | The README does not render as the package description. Read the message; usually a broken table or a link. | `README.md` |
| `git tag -a` says `Please tell me who you are` | Git does not know your name and e-mail on this computer: `git config user.name "Your Name"` and `git config user.email "you@example.org"`, then tag again. | `git config --list` |
| `uv build` prints a `SetuptoolsDeprecationWarning` | The build was clean when this page was written, so something in `pyproject.toml` has changed since, or the build tool is newer. Read the warning: it names the setting and the date by which it must change. Fix it in a commit of its own. | `pyproject.toml` |
| `/tmp/fud-release-check/bin/pip: No such file` | An environment made with `uv venv` has no `pip`. Use `uv pip ...` with `--python <environment>/bin/python`, as the steps do. | |
| The tag is wrong or on the wrong commit (before it was pushed) | `git tag -d vX.Y.Z`, fix, tag again. | `git tag -n` |
| The tag was pushed with a mistake | Do not move it: people may have installed it. Make the next patch release (X.Y.Z+1) and say so in the changelog. | |
| The release was made and a ship has a problem with it | The data officer goes back to the previous tag ([Roll back and uninstall](rollback-and-uninstall.md)); then fix forward with a patch release. | |
