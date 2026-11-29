"""Load and validate the YAML configuration. Every problem is reported at once."""
import copy
import math
import os
from dataclasses import dataclass, field

import yaml

PRODUCT_NAMES = ("sea_ice", "sst_mur", "chlorophyll_noaa20", "argo", "argo_bgc", "drifters",
                 "currents_sea_level", "waves", "chlorophyll_copernicus", "sst_ostia")
VOYAGE_SOURCES = ("openvdm", "fixed", "command", "date")
POSITION_SOURCES = ("csv", "erddap", "influx", "fixed")
HEMISPHERES = ("antarctic", "arctic", "both", "none")
TOP_LEVEL = ("voyage", "position", "output", "products", "accounts", "metadata", "skip_voyages", "state_file", "cache_dir")
POSITIVE_OPTIONS = ("radius_km", "days")
# The settings each block understands, checked against what the user wrote (not the merged defaults).
VOYAGE_KEYS = {"openvdm": ("url",), "fixed": ("id",), "command": ("run",), "date": ()}
POSITION_KEYS = {"csv": ("path", "columns", "time_format"), "fixed": ("latitude", "longitude"),
                 "erddap": ("url", "dataset", "columns"), "influx": ("url", "org", "query", "token_env")}
POSITION_COLUMN_KEYS = ("time", "latitude", "longitude")
OUTPUT_KEYS = ("folder", "netcdf", "influx", "root")
INFLUX_KEYS = ("enabled", "url", "org", "bucket", "token_env")
METADATA_KEYS = ("institution", "creator_name", "platform")
PRODUCT_KEYS = {"sea_ice": ("hemisphere",), "argo": ("radius_km", "days"), "argo_bgc": ("radius_km", "days"), "drifters": ("radius_km",)}
CREDENTIAL_KEYS = ("password", "passwd", "secret", "token", "username", "user", "api_key", "apikey")

DEFAULT_CACHE_DIR = "~/.cache/free_underway_data"
DEFAULTS = {
    "position": {"max_age_hours": 3.0, "time_format": "%Y-%m-%d %H:%M"},
    "output": {"folder": "satellite_and_argo_data", "netcdf": False,
               "influx": {"enabled": False, "token_env": "INFLUX_TOKEN", "bucket": "satellite_context"}},
    "accounts": {"env_file": None},
    "metadata": {"institution": "", "creator_name": "", "platform": ""},
    "skip_voyages": [],
    "state_file": "~/.local/state/free_underway_data/state.json",
    "cache_dir": DEFAULT_CACHE_DIR,
}


class ConfigError(Exception):
    """The configuration is wrong; the message lists every problem found."""


@dataclass
class Config:
    voyage: dict
    position: dict
    output: dict
    products: dict
    accounts: dict
    metadata: dict
    skip_voyages: list
    state_file: str
    cache_dir: str
    notes: list = field(default_factory=list)      # things `check` says about a default that was used


def _merge(base, over):
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else copy.deepcopy(v)
    return out


def _unique(*groups):
    return tuple(dict.fromkeys(k for g in groups for k in g))


def _unknown(block, name, known, errors):
    """One error per key the user wrote in `block` that is not in `known`."""
    if not isinstance(block, dict):
        return
    for k in block:
        if str(k) not in known:
            errors.append(f"{name}.{k} is not a known setting (known: {', '.join(known)})")


def _check_keys(raw, errors):
    voyage, position = raw.get("voyage") or {}, raw.get("position") or {}
    vsrc, psrc = (v if isinstance(v, str) else None for v in (voyage.get("source"), position.get("source")))
    _unknown(voyage, "voyage", ("source",) + (VOYAGE_KEYS[vsrc] if vsrc in VOYAGE_KEYS else _unique(*VOYAGE_KEYS.values())), errors)
    _unknown(position, "position", ("source", "max_age_hours") + (POSITION_KEYS[psrc] if psrc in POSITION_KEYS
                                                                   else _unique(*POSITION_KEYS.values())), errors)
    if psrc in (None, "csv", "erddap") or psrc not in POSITION_KEYS:
        _unknown(position.get("columns"), "position.columns", POSITION_COLUMN_KEYS, errors)
    output = raw.get("output") or {}
    _unknown(output, "output", OUTPUT_KEYS, errors)
    _unknown(output.get("influx"), "output.influx", INFLUX_KEYS, errors)
    _unknown(raw.get("metadata"), "metadata", METADATA_KEYS, errors)
    accounts = raw.get("accounts") or {}
    for k in accounts:
        if str(k).lower() in CREDENTIAL_KEYS:
            errors.append(f"accounts.{k}: credentials never go in this file; put them in the file named by accounts.env_file "
                          "(see docs/sops/credentials.md)")
        elif k != "env_file":
            errors.append(f"accounts.{k} is not a known setting (known: env_file)")
        if isinstance(accounts[k], dict):          # a credential hidden one level down is still a credential
            for sub in accounts[k]:
                if str(sub).lower() in CREDENTIAL_KEYS:
                    errors.append(f"accounts.{k}.{sub}: credentials never go in this file; put them in the file named by "
                                  "accounts.env_file (see docs/sops/credentials.md)")


def _in_range(v, limit):
    """True for a finite number within +-limit; a number written as text ("-60.5") counts, as float() reads it."""
    if isinstance(v, bool) or not isinstance(v, (int, float, str)):
        return False
    try:
        x = float(v)
    except ValueError:
        return False
    return math.isfinite(x) and abs(x) <= limit


def _need(section, name, keys, errors):
    for k in keys:
        if section.get(k) in (None, ""):
            errors.append(f"{name}.{k} is required")


def _products(raw, errors, notes=None):
    out = {}
    if isinstance(raw, list) and all(isinstance(n, str) for n in raw):
        raw = {n: {} for n in raw}
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        errors.append("products must be a mapping of product name to options, or a list of names")
        return {}
    for name in PRODUCT_NAMES:
        if name not in raw:
            continue
        if raw[name] is not None and not isinstance(raw[name], dict):
            errors.append(f"products.{name} must be a block of options (or left empty)")
            continue
        opts = dict(raw[name] or {})
        _unknown(opts, f"products.{name}", ("enabled",) + PRODUCT_KEYS.get(name, ()), errors)
        if opts.pop("enabled", True) is False:
            continue
        if name == "sea_ice":
            if "hemisphere" not in opts and notes is not None:
                notes.append("sea_ice: hemisphere not set, using antarctic")
            opts.setdefault("hemisphere", "antarctic")
            if opts["hemisphere"] not in HEMISPHERES:
                errors.append(f"products.sea_ice.hemisphere must be one of {', '.join(HEMISPHERES)}, not {opts['hemisphere']!r}")
            elif opts["hemisphere"] == "none":
                continue
        for key in POSITIVE_OPTIONS:
            if key in opts and (isinstance(opts[key], bool) or not isinstance(opts[key], (int, float)) or opts[key] <= 0):
                errors.append(f"products.{name}.{key} must be a positive number")
        out[name] = opts
    for name in raw:
        if name not in PRODUCT_NAMES:
            errors.append(f"products.{name} is not a known product (known: {', '.join(PRODUCT_NAMES)})")
    if not out and not any(e.startswith("products.") for e in errors):
        errors.append("no products are enabled")
    return out


def load_config(source):
    if isinstance(source, (str, os.PathLike)):
        path = os.path.expanduser(source)
        try:
            with open(path) as f:
                raw = yaml.safe_load(f) or {}
        except OSError as e:
            raise ConfigError(f"- cannot read the configuration file {path}: {e.strerror or e}") from None
        except yaml.YAMLError as e:
            mark = getattr(e, "problem_mark", None)
            where = f" (line {mark.line + 1}, column {mark.column + 1})" if mark else ""
            raise ConfigError(f"- {path} is not valid YAML{where}: {getattr(e, 'problem', None) or e}") from None
    else:
        raw = source
    if not isinstance(raw, dict):
        raise ConfigError("- the configuration must be a mapping of settings (voyage, position, output, products, ...)")
    errors = [f"unknown top-level key {k!r} (known: {', '.join(TOP_LEVEL)})" for k in raw if k not in TOP_LEVEL]
    shape = []
    for key in ("voyage", "position", "output", "accounts", "metadata"):
        if raw.get(key) is not None and not isinstance(raw[key], dict):
            shape.append(f"{key} must be a block of settings (key: value lines), not {type(raw[key]).__name__}")
    if shape:  # later code assumes these are blocks, so stop here
        raise ConfigError("\n".join("- " + e for e in errors + shape))
    _check_keys(raw, errors)
    cfg = _merge(DEFAULTS, {k: v for k, v in raw.items() if k != "products"})
    voyage, position, output = raw.get("voyage") or {}, cfg["position"], cfg["output"]
    if not isinstance(cfg["skip_voyages"], list) and cfg["skip_voyages"] is not None:
        errors.append("skip_voyages must be a list of voyage IDs")
    for label, flag in (("output.netcdf", output["netcdf"]),
                        ("output.influx.enabled", output["influx"].get("enabled") if isinstance(output["influx"], dict) else None)):
        if flag is not None and not isinstance(flag, bool):
            errors.append(f"{label} must be true or false")
    if not isinstance(output["influx"], dict):
        errors.append("output.influx must be a block of settings (key: value lines)")
    if voyage.get("source") not in VOYAGE_SOURCES:
        errors.append(f"voyage.source must be one of {', '.join(VOYAGE_SOURCES)}")
    else:
        _need(voyage, "voyage", {"openvdm": ["url"], "fixed": ["id"], "command": ["run"], "date": []}[voyage["source"]], errors)
    if position.get("source") not in POSITION_SOURCES:
        errors.append(f"position.source must be one of {', '.join(POSITION_SOURCES)}")
    else:
        kind = position["source"]
        _need(position, "position", {"csv": ["path", "columns"], "fixed": ["latitude", "longitude"],
                                     "erddap": ["url", "dataset", "columns"], "influx": ["url", "org", "query"]}[kind], errors)
        if kind == "fixed":
            for key, limit in (("latitude", 90), ("longitude", 360)):
                v = position.get(key)
                if v is not None and not _in_range(v, limit):
                    errors.append(f"position.{key} must be a number between -{limit} and {limit}")
        if kind in ("csv", "erddap") and isinstance(position.get("columns"), dict):
            _need(position["columns"], "position.columns", ["time", "latitude", "longitude"], errors)
    _need(output, "output", ["root"], errors)
    if isinstance(output["influx"], dict) and output["influx"].get("enabled"):
        _need(output["influx"], "output.influx", ["url", "org"], errors)
    notes = []
    products = _products(raw.get("products"), errors, notes)
    if errors:
        raise ConfigError("\n".join("- " + e for e in errors))
    return Config(voyage=voyage, position=position, output=output, products=products, accounts=cfg["accounts"],
                  metadata=cfg["metadata"], skip_voyages=[str(v) for v in (cfg["skip_voyages"] or [])],
                  state_file=os.path.expanduser(cfg["state_file"]), cache_dir=os.path.expanduser(cfg["cache_dir"]), notes=notes)
