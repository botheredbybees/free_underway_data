"""No ticket numbers, internal addresses or ship-host names in the files that ship."""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
FORBIDDEN = re.compile(r"NDO-\d+|172\.16\.|Skippy|NuyinAPI|aad\.gov\.au")
SKIP_DIRS = {"superpowers", ".superpowers", "golden", ".venv", "__pycache__", ".git", "out"}
SUFFIXES = {".py", ".md", ".yaml", ".yml", ".toml", ".txt", ".cfg"}


def shipped_files():
    for p in ROOT.rglob("*"):
        if not p.is_file() or p.suffix not in SUFFIXES or SKIP_DIRS & set(p.relative_to(ROOT).parts):
            continue
        if p.name == "test_scrub.py":
            continue
        yield p


def test_no_internal_references():
    hits = []
    for p in shipped_files():
        for n, line in enumerate(p.read_text(errors="replace").splitlines(), 1):
            if FORBIDDEN.search(line):
                hits.append(f"{p.relative_to(ROOT)}:{n}: {line.strip()[:80]}")
    assert not hits, "\n".join(hits)
