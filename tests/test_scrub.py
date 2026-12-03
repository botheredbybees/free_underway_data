"""Nothing that points at a private system may be in any file that is, or could become, part of the public repository.

The rule: every tracked text file, plus every untracked file that git does not ignore (`git ls-files`, and `git ls-files --others
--exclude-standard`), whatever its suffix or none, is searched for the patterns below. Skipped: binary files (a NUL byte in the first
4 KB), `.venv`, and `tests/golden/responses/` (recorded public server answers). This file is scanned like any other: the patterns and the
strings the tests plant are written in pieces, so that the file does not contain them.
"""
import pathlib
import re
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent

# (what it is, pattern). Adjacent string literals are joined by Python: the pieces keep this file from matching its own patterns.
FORBIDDEN = [
    ("ticket number", r"ND" "O-\\d+"),
    ("private IPv4 address 172.16-31", r"(?<![\d.])172\." r"(1[6-9]|2\d|3[01])\.\d+\.\d+"),
    ("private IPv4 address 192.168", r"(?<![\d.])192\." r"168\.\d+\.\d+"),
    ("private IPv4 address 10", r"(?<![\d.])10\." r"\d+\.\d+\.\d+"),
    ("ship server name", "Skip" "py"),
    ("internal database name", "Nuyin" "API"),
    ("organisation e-mail address", r"@(?:[\w-]+\.)*aad\." r"gov\.au"),
    ("organisation account name", "ausant" "arctic"),
    ("author's home folder", "/home/" "bbb"),
    ("ship user's home folder", "/home/" "aa" "dc"),
    ("legacy repository name", "cron_jobs_on_" "skip" "py"),
    ("private machine name", "GB" "10"),
]
COMPILED = [(label, re.compile(pattern, re.IGNORECASE)) for label, pattern in FORBIDDEN]
SKIP_PREFIXES = ("tests/golden/responses/", ".venv/")


def _git_lines(root, *args):
    out = subprocess.run(["git", *args, "-z"], cwd=root, capture_output=True, check=True).stdout
    return [n.decode() for n in out.split(b"\0") if n]


def candidate_files(root):
    """Tracked files and untracked-but-not-ignored files, as paths relative to root, sorted, without duplicates."""
    names = set(_git_lines(root, "ls-files")) | set(_git_lines(root, "ls-files", "--others", "--exclude-standard"))
    return sorted(n for n in names if not n.startswith(SKIP_PREFIXES))


def is_binary(path):
    with open(path, "rb") as f:
        return b"\0" in f.read(4096)


def scan(root):
    """Lines that match a forbidden pattern: 'path:line: what: text'. Empty when the tree is clean."""
    root = pathlib.Path(root)
    hits = []
    for name in candidate_files(root):
        p = root / name
        if not p.is_file() or is_binary(p):          # a deleted-but-listed file, or a link to nowhere, is not a file to read
            continue
        for n, line in enumerate(p.read_text(errors="replace").splitlines(), 1):
            for label, rx in COMPILED:
                if rx.search(line):
                    hits.append(f"{name}:{n}: {label}: {line.strip()[:80]}")
    return hits


def test_no_internal_references_in_any_file_that_could_be_published():
    hits = scan(ROOT)
    assert not hits, "\n".join(hits)


# --- the scanner itself: it must find each pattern, in files of any kind, and pass a clean tree ------------------------------------
PLANTED = {
    "ticket number": "ND" "O-1234",
    "private IPv4 address 172.16-31": "172." "16.29.7",
    "private IPv4 address 172.16-31 (31)": "172." "31.0.1",
    "private IPv4 address 192.168": "192." "168.1.20",
    "private IPv4 address 10": "10." "1.2.3",
    "ship server name": "Skip" "py",
    "internal database name": "Nuyin" "API",
    "organisation e-mail address": "someone@aad." "gov.au",
    "organisation e-mail address (subdomain)": "someone@mail.aad." "gov.au",
    "organisation account name": "ausant" "arctic_x",
    "author's home folder": "/home/" "bbb/x",
    "ship user's home folder": "/home/" "aa" "dc/x",
    "legacy repository name": "cron_jobs_on_" "skip" "py",
    "private machine name": "GB" "10",
}


def make_repo(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "clean.md").write_text("A clean file. Voyage VOYAGE01, organisation MYORG, address 203.0.113.9, version 1.2.3.\n")
    subprocess.run(["git", "add", "clean.md"], cwd=tmp_path, check=True)
    return tmp_path


def test_every_pattern_is_covered_by_a_planted_string():
    for label, _ in FORBIDDEN:
        assert any(k.startswith(label) for k in PLANTED), label


def test_a_clean_tree_passes(tmp_path):
    make_repo(tmp_path)
    assert scan(tmp_path) == []


def test_public_organisation_names_are_allowed(tmp_path):
    """The data centre's acronym and its public data portal are public provenance: they must not be reported. Only staff or team
    e-mail addresses at the organisation's domain, and its account name (private systems), are."""
    make_repo(tmp_path)
    (tmp_path / "provenance.md").write_text(
        "Data are published through the AA" "DC (https://data.aad." "gov.au/metadata/AAS_4652).\n")
    subprocess.run(["git", "add", "provenance.md"], cwd=tmp_path, check=True)
    assert scan(tmp_path) == []


@pytest.mark.parametrize("label", sorted(PLANTED))
@pytest.mark.parametrize("filename,tracked", [("data.json", True), ("LICENSE2", True), ("notes.json", False), ("README", False)])
def test_a_planted_string_is_reported_in_json_and_suffixless_files(tmp_path, label, filename, tracked):
    make_repo(tmp_path)
    (tmp_path / filename).write_text(f"line one\nsee {PLANTED[label]} here\n")
    if tracked:
        subprocess.run(["git", "add", filename], cwd=tmp_path, check=True)
    hits = scan(tmp_path)
    expected = label.split(" (")[0]
    assert hits and all(h.startswith(f"{filename}:2: ") for h in hits), hits       # found, in that file, on that line only
    assert any(f": {expected}: " in h for h in hits), hits                         # and under the pattern that is meant to catch it


@pytest.mark.parametrize("label", sorted(k for k, v in PLANTED.items() if v != v.lower() or v != v.upper()))
@pytest.mark.parametrize("change", [str.lower, str.upper])
def test_the_patterns_are_not_case_sensitive(tmp_path, label, change):
    # the patterns are meant to be case-insensitive (re.IGNORECASE): a name written in capitals or small letters is just as private
    make_repo(tmp_path)
    (tmp_path / "notes.txt").write_text(f"see {change(PLANTED[label])} here\n")
    expected = label.split(" (")[0]
    assert any(f": {expected}: " in h for h in scan(tmp_path))


def test_a_planted_string_in_a_subfolder_and_a_hidden_file_is_reported(tmp_path):
    make_repo(tmp_path)
    (tmp_path / "a" / "b").mkdir(parents=True)
    (tmp_path / "a" / "b" / "deep.txt").write_text(PLANTED["ship server name"] + "\n")
    (tmp_path / ".hidden").write_text(PLANTED["ticket number"] + "\n")
    assert sorted(h.split(":")[0] for h in scan(tmp_path)) == [".hidden", "a/b/deep.txt"]


def test_ignored_files_binary_files_the_recorded_answers_and_the_venv_are_skipped(tmp_path):
    make_repo(tmp_path)
    (tmp_path / ".gitignore").write_text("secret_notes.txt\n")
    (tmp_path / "secret_notes.txt").write_text(PLANTED["ticket number"] + "\n")          # git ignores it: never published
    (tmp_path / "blob.bin").write_bytes(b"\0\1\2" + PLANTED["ticket number"].encode())    # binary
    (tmp_path / "tests" / "golden" / "responses").mkdir(parents=True)
    (tmp_path / "tests" / "golden" / "responses" / "x.json").write_text(PLANTED["ship server name"] + "\n")
    (tmp_path / ".venv" / "lib").mkdir(parents=True)
    (tmp_path / ".venv" / "lib" / "m.py").write_text(PLANTED["ship server name"] + "\n")
    hits = scan(tmp_path)
    assert hits == [] or all(h.startswith(".gitignore") for h in hits), hits


def test_the_golden_folder_outside_the_recorded_answers_is_scanned(tmp_path):
    make_repo(tmp_path)
    (tmp_path / "tests" / "golden").mkdir(parents=True)
    (tmp_path / "tests" / "golden" / "README.txt").write_text(PLANTED["legacy repository name"] + "\n")
    assert {h.split(":")[0] for h in scan(tmp_path)} == {"tests/golden/README.txt"}


def test_a_tracked_file_that_was_deleted_from_disk_does_not_crash(tmp_path):
    make_repo(tmp_path)
    (tmp_path / "clean.md").unlink()
    assert scan(tmp_path) == []


def test_this_file_is_scanned_like_any_other_and_holds_no_forbidden_text(tmp_path):
    """The test file lists the patterns and plants strings, so it is the file most likely to trip the scan: copy it into a
    repository and prove it is read there (a string planted in the copy is found) and that, unmodified, it is clean."""
    make_repo(tmp_path)
    copy = tmp_path / "tests" / "test_scrub.py"
    copy.parent.mkdir()
    copy.write_text(pathlib.Path(__file__).read_text())
    assert scan(tmp_path) == []
    copy.write_text(copy.read_text() + "\n# " + PLANTED["ship server name"] + "\n")
    assert {h.split(":")[0] for h in scan(tmp_path)} == {"tests/test_scrub.py"}
