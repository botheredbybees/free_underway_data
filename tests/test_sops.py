"""The SOPs are part of the product: they must exist, follow the template, and every command in the docs must be one the real
parser accepts."""
import re
import shlex
from pathlib import Path

import pytest

from free_underway_data.cli import build_parser

ROOT = Path(__file__).resolve().parent.parent
SOPS = sorted((ROOT / "docs" / "sops").glob("*.md"))
HEADINGS = ["## Purpose", "## When to use it", "## Before you start", "## Steps", "## How to check it worked",
            "## If it goes wrong"]
EXPECTED_SHIP = {"install", "update", "rollback-and-uninstall", "integrate-with-ship-systems", "send-outputs-ashore",
                 "operate-and-monitor", "voyage-start-and-end", "troubleshoot", "credentials", "recover-and-rebuild",
                 "publish-derived-data"}
EXPECTED_MAINTAINER = {"add-a-source", "add-an-output", "release"}      # written separately; not required yet
COMMANDS = ("run", "check", "backfill", "netcdf", "--version", "--help")
DOC_FILES = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md")), *sorted((ROOT / "docs" / "sops").glob("*.md")),
             *sorted((ROOT / "examples").rglob("*.md"))]


def sop_files():
    return [p for p in SOPS if p.name != "README.md"]


def test_every_ship_sop_exists_and_is_in_the_index():
    names = {p.stem for p in sop_files()}
    assert EXPECTED_SHIP <= names
    index = (ROOT / "docs/sops/README.md").read_text()
    for n in EXPECTED_SHIP:
        assert f"({n}.md)" in index, n


@pytest.mark.parametrize("path", sop_files(), ids=lambda p: p.stem)
def test_sop_has_the_standard_headings_in_order(path):
    text = path.read_text()
    assert re.search(r"^Who: .+\nTime: .+", text, re.M), "needs a Who: line and a Time: line under the title"
    positions = [text.find("\n" + h + "\n") for h in HEADINGS]
    assert all(p >= 0 for p in positions), [h for h, p in zip(HEADINGS, positions) if p < 0]
    assert positions == sorted(positions)


def commands(text):
    """The `free-underway-data <command> ...` lines in bash blocks. Output lines (in plain blocks) are not commands."""
    for block in re.findall(r"```bash\n(.*?)```", text, re.S):
        for line in block.splitlines():
            line = line.strip().lstrip("$ ").strip()
            m = re.search(r"free-underway-data (\S+)", line)
            if m and m.group(1) in COMMANDS and re.match(r"(\S*/)?free-underway-data ", line):
                yield line


def to_argv(line):
    line = line.split("|")[0].split(">>")[0].split("2>&1")[0]
    line = re.sub(r"<[^>]+>", "X", line)
    return shlex.split(line)[1:]


@pytest.mark.parametrize("path", DOC_FILES, ids=lambda p: str(p.relative_to(ROOT)))
def test_every_free_underway_data_command_in_the_docs_is_accepted_by_the_real_parser(path):
    for line in commands(path.read_text()):
        argv = to_argv(line)
        if argv[:1] in (["--version"], ["--help"]) or "--help" in argv:
            continue
        try:
            build_parser().parse_args(argv)
        except SystemExit as e:
            raise AssertionError(f"{path.name}: the parser rejects: {line}") from e


def test_the_command_finder_sees_the_commands_and_skips_output():
    text = ("```bash\n~/fud-venv/bin/free-underway-data check --config c.yaml\nfree-underway-data run --config c.yaml --dry-run | tail -n 1\n```\n"
            "```\nfree-underway-data MYVOYAGE01: sea_ice ok: 1 row(s)\n```\n"
            "```bash\nrm -rf ~/fud-venv   # free-underway-data is mentioned here but this is not a command\n```\n")
    found = list(commands(text))
    assert len(found) == 2
    assert to_argv(found[0]) == ["check", "--config", "c.yaml"]
    assert to_argv(found[1]) == ["run", "--config", "c.yaml", "--dry-run"]
    with pytest.raises(SystemExit):
        build_parser().parse_args(to_argv("free-underway-data run --colour blue"))


def test_the_sops_use_commands_at_all():
    n = sum(len(list(commands(p.read_text()))) for p in sop_files())
    assert n >= 25, n


@pytest.mark.parametrize("path", [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md")), *sop_files(), SOPS[0].parent / "README.md"],
                         ids=lambda p: str(p.relative_to(ROOT)))
def test_relative_links_resolve(path):
    for target in re.findall(r"\]\(([^)#\s]+?)(?:#[^)]*)?\)", path.read_text()):
        if re.match(r"[a-z]+://", target) or target.startswith("mailto:"):
            continue
        assert (path.parent / target).exists(), f"{path.name}: broken link {target}"
