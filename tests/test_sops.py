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
                 "publish-derived-data", "history-past-voyages"}
EXPECTED_MAINTAINER = {"add-a-source", "add-an-output", "release"}
COMMANDS = ("run", "check", "backfill", "netcdf", "history", "--version", "--help")
DOC_FILES = [ROOT / "README.md", ROOT / "CONTRIBUTING.md", ROOT / "CHANGELOG.md", *sorted((ROOT / "docs").glob("*.md")), *sorted((ROOT / "docs" / "sops").glob("*.md")),
             *sorted((ROOT / "examples").rglob("*.md"))]


def sop_files():
    return [p for p in SOPS if p.name != "README.md"]


def test_every_sop_exists_and_is_in_the_index():
    names = {p.stem for p in sop_files()}
    assert EXPECTED_SHIP | EXPECTED_MAINTAINER <= names
    index = (ROOT / "docs/sops/README.md").read_text()
    for n in EXPECTED_SHIP | EXPECTED_MAINTAINER:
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


@pytest.mark.parametrize("path", [ROOT / "README.md", ROOT / "CONTRIBUTING.md", ROOT / "CHANGELOG.md", *sorted((ROOT / "docs").glob("*.md")),
                                  *sop_files(), SOPS[0].parent / "README.md"], ids=lambda p: str(p.relative_to(ROOT)))
def test_relative_links_resolve(path):
    for target in re.findall(r"\]\(([^)#\s]+?)(?:#[^)]*)?\)", path.read_text()):
        if re.match(r"[a-z]+://", target) or target.startswith("mailto:"):
            continue
        assert (path.parent / target).exists(), f"{path.name}: broken link {target}"


def test_the_readme_links_the_contributing_guide_and_the_changelog():
    text = (ROOT / "README.md").read_text()
    assert "](CONTRIBUTING.md)" in text and "](CHANGELOG.md)" in text


def test_the_changelog_has_an_entry_for_the_current_version():
    from free_underway_data import __version__
    text = (ROOT / "CHANGELOG.md").read_text()
    assert re.search(rf"^## {re.escape(__version__)}( - \d{{4}}-\d{{2}}-\d{{2}})?$", text, re.M), f"no '## {__version__} - <date>' heading"


def test_contributing_points_at_the_three_maintainer_sops():
    text = (ROOT / "CONTRIBUTING.md").read_text()
    for name in EXPECTED_MAINTAINER:
        assert f"docs/sops/{name}.md" in text, name


def dedent(block):
    import textwrap
    return textwrap.dedent(block).strip("\n")


@pytest.mark.parametrize("sop, folder", [("add-a-source", "add_a_source"), ("add-an-output", "add_an_output")])
def test_the_python_in_a_worked_example_sop_is_the_tested_code(sop, folder):
    """Every ```python block in the two worked-example SOPs is a piece of a file in examples/<folder>/ (so the page cannot drift
    from the tested code). A block that is an illustration and not from the files is marked with <!-- illustration -->."""
    text = (ROOT / "docs" / "sops" / f"{sop}.md").read_text()
    sources = "\n".join(p.read_text() for p in sorted((ROOT / "examples" / folder).glob("*.py")))
    n = 0
    for m in re.finditer(r"(<!-- illustration[^>]*-->\s*\n)?^[ ]*```python\n(.*?)^[ ]*```", text, re.S | re.M):
        if m.group(1):
            continue
        n += 1
        assert dedent(m.group(2)) in sources, f"{sop}.md: a python block is not in examples/{folder}/:\n{dedent(m.group(2))[:300]}"
    assert n >= 2, "the SOP should show the example code"


@pytest.mark.parametrize("path", sop_files(), ids=lambda p: p.stem)
def test_no_template_markers_are_left_in_a_sop(path):
    assert not re.search(r"@@(FILE|EXCERPT|DIFF|TABLE)", path.read_text())
