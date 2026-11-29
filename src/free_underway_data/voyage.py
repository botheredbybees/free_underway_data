import datetime as dt
import re
import subprocess

import requests


VOYAGE_RE = re.compile(r"[A-Za-z0-9_]+")


def _checked(value):
    if isinstance(value, int) and not isinstance(value, bool):
        value = str(value)                     # YAML reads an unquoted 202627010 as a number
    if not isinstance(value, str) or not VOYAGE_RE.fullmatch(value):
        raise RuntimeError(f"{value!r} is not a voyage ID (letters, digits and underscore only)")
    return value


def current_voyage(url, get=None):
    """The voyage OpenVDM is on. getCruiseID answers {"cruiseID": "202627010"}; anything else is an error, not a voyage."""
    get = get or requests.get
    r = get(url, timeout=30)
    r.raise_for_status()
    try:
        voyage = r.json()['cruiseID']
    except (ValueError, KeyError, TypeError):
        raise RuntimeError(f'OpenVDM getCruiseID answered without a cruiseID: {r.text[:80]!r}')
    if not isinstance(voyage, str) or not re.fullmatch(r'[A-Za-z0-9_]+', voyage):
        raise RuntimeError(f'OpenVDM getCruiseID gave {voyage!r}, which is not a voyage ID')
    return voyage


def resolve_voyage(cfg, now, get=None, run=None):
    kind = cfg["source"]
    if kind == "openvdm":
        return current_voyage(cfg["url"], get)
    if kind == "fixed":
        return _checked(cfg["id"])
    if kind == "date":
        return now.astimezone(dt.timezone.utc).strftime("%Y%m%d")
    # command: the config file is trusted local input; stdout is checked like any other voyage ID
    run = run or subprocess.run
    try:
        r = run(cfg["run"], shell=True, capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired:
        raise RuntimeError("voyage command timed out after 30 s") from None
    if r.returncode != 0:
        raise RuntimeError(f"voyage command exit {r.returncode}")
    return _checked(r.stdout.strip())
