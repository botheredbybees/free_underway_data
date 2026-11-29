import re
from pathlib import Path
import subprocess
import sys

import free_underway_data


def test_version_string():
    assert free_underway_data.__version__ == "0.1.0"


def test_module_runs_and_reports_the_version():
    r = subprocess.run([sys.executable, "-m", "free_underway_data", "--version"], capture_output=True, text=True)
    assert r.returncode == 0
    assert r.stdout.strip() == "0.1.0"


def test_the_version_in_pyproject_and_in_the_package_agree():
    text = (Path(__file__).resolve().parent.parent / "pyproject.toml").read_text()
    assert re.search(r'^version = "([^"]+)"', text, re.M).group(1) == free_underway_data.__version__
