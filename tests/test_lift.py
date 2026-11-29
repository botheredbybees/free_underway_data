import importlib.util
import json
import subprocess
import sys
from pathlib import Path

LIFT = Path(__file__).resolve().parent.parent / "scripts" / "lift.py"

# Ticket keys are built by concatenation so this file passes the scrub test.
T = "ND" + "O-"


def run(*args, expect=0):
    r = subprocess.run([sys.executable, str(LIFT), *args], capture_output=True, text=True)
    assert r.returncode == expect, r.stderr
    return r


def load_lift():
    spec = importlib.util.spec_from_file_location("lift", LIFT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


SRC = (
    "a = 1\n# note (" + T + "1345)\ndef f():\n    \"\"\"Does it (" + T + "1352, " + T + "1361).\"\"\"\n"
    "    return a\n\nb = 2\n"
)


def test_copy_is_byte_exact_apart_from_ticket_references(tmp_path):
    (tmp_path / "s.py").write_text(SRC)
    run("copy", "--src", str(tmp_path / "s.py"), "--lines", "2-5", "--dest", str(tmp_path / "d.py"))
    assert (tmp_path / "d.py").read_text() == '# note\ndef f():\n    """Does it."""\n    return a\n'


def test_copy_refuses_to_overwrite_and_append_adds(tmp_path):
    (tmp_path / "s.py").write_text(SRC)
    dest = tmp_path / "d.py"
    run("copy", "--src", str(tmp_path / "s.py"), "--lines", "1-1", "--dest", str(dest))
    run("copy", "--src", str(tmp_path / "s.py"), "--lines", "7-7", "--dest", str(dest), expect=1)
    run("copy", "--src", str(tmp_path / "s.py"), "--lines", "7-7", "--dest", str(dest), "--append")
    assert dest.read_text() == "a = 1\nb = 2\n"


def test_copy_takes_several_ranges_in_order(tmp_path):
    (tmp_path / "s.py").write_text(SRC)
    run("copy", "--src", str(tmp_path / "s.py"), "--lines", "7-7,1-1", "--dest", str(tmp_path / "d.py"))
    assert (tmp_path / "d.py").read_text() == "b = 2\na = 1\n"


TESTS = "import satellite_and_argo_sidecars as sat\n\n\ndef helper():\n    return sat.fnum(1)\n\n\ndef test_a():\n    assert helper() == sat.fnum(1)\n\n\ndef test_b():\n    pass\n"


def test_tests_rewrites_sat_prefix_and_prints_imports(tmp_path):
    (tmp_path / "t.py").write_text(TESTS)
    (tmp_path / "map.json").write_text(json.dumps({"fnum": "util"}))
    r = run("tests", "--src", str(tmp_path / "t.py"), "--names", "helper,test_a", "--dest", str(tmp_path / "o.py"),
            "--map", str(tmp_path / "map.json"))
    out = (tmp_path / "o.py").read_text()
    assert "sat." not in out and "fnum(1)" in out and "def test_b" not in out
    assert "from free_underway_data.util import fnum" in r.stdout


def test_tests_reports_a_leftover_sat_token(tmp_path):
    (tmp_path / "t.py").write_text("def test_c(monkeypatch):\n    monkeypatch.setattr(sat, 'PRODUCTS', {})\n")
    (tmp_path / "map.json").write_text("{}")
    r = run("tests", "--src", str(tmp_path / "t.py"), "--names", "test_c", "--dest", str(tmp_path / "o.py"),
            "--map", str(tmp_path / "map.json"), expect=1)
    assert "line 2" in r.stderr and "sat" in r.stderr


def test_copy_keeps_tabs_and_a_missing_final_newline(tmp_path):
    (tmp_path / "s.py").write_bytes(("x = 1\n\ty = 2  # keep (" + T + "9)\nlast = 3").encode())
    run("copy", "--src", str(tmp_path / "s.py"), "--lines", "2-3", "--dest", str(tmp_path / "d.py"))
    assert (tmp_path / "d.py").read_bytes() == b"\ty = 2  # keep\nlast = 3"


def test_copy_preserves_crlf_line_endings(tmp_path):
    (tmp_path / "s.py").write_bytes(b"a = 1\r\nb = 2 (" + (T + "5").encode() + b")\r\nc = 3\r\n")
    run("copy", "--src", str(tmp_path / "s.py"), "--lines", "1-2", "--dest", str(tmp_path / "d.py"))
    assert (tmp_path / "d.py").read_bytes() == b"a = 1\r\nb = 2\r\n"


def test_scrub_line_removes_only_ticket_references():
    scrub_line = load_lift().scrub_line
    assert scrub_line("x (" + T + "1345, " + T + "1361)\n") == "x\n"
    assert scrub_line("x (" + T + "1352)\n") == "x\n"
    assert scrub_line(T + "1234: text\n") == "text\n"
    assert scrub_line("  # " + T + "1234: text\n") == "  # text\n"


def test_scrub_line_leaves_text_that_only_mentions_the_prefix():
    scrub_line = load_lift().scrub_line
    for line in ("see NDO notes (NDO)\n", "NDO: nothing here\n", "x = 'NDO-'  # (NDO-x)\n"):
        assert scrub_line(line) == line
