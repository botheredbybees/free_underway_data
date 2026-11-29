"""Load and validate the YAML configuration. Every problem is reported at once."""
import copy
import os
from dataclasses import dataclass

import yaml

PRODUCT_NAMES = ("sea_ice", "sst_mur", "chlorophyll_noaa20", "argo", "argo_bgc", "drifters",
                 "currents_sea_level", "waves", "chlorophyll_copernicus", "sst_ostia")
VOYAGE_SOURCES = ("openvdm", "fixed", "command", "date")
POSITION_SOURCES = ("csv", "erddap", "influx", "fixed")
HEMISPHERES = ("antarctic", "arctic", "both", "none")
TOP_LEVEL = ("voyage", "position", "output", "products", "accounts", "metadata", "skip_voyages", "state_file", "cache_dir")
POSITIVE_OPTIONS = ("radius_km", "days")

DEFAULTS = {
    "position": {"max_age_hours": 3.0, "time_format": "%Y-%m-%d %H:%M"},
    "output": {"folder": "satellite_and_argo_data", "netcdf": False,
               "influx": {"enabled": False, "token_env": "INFLUX_TOKEN", "bucket": "satellite_context"}},
    "accounts": {"env_file": None},
    "metadata": {"institution": "", "creator_name": "", "platform": ""},
    "skip_voyages": [],
    "state_file": "~/.local/state/free_underway_data/state.json",
    "cache_dir": "~/.cache/free_underway_data",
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


def _merge(base, over):
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else copy.deepcopy(v)
    return out


def _need(section, name, keys, errors):
    for k in keys:
        if section.get(k) in (None, ""):
            errors.append(f"{name}.{k} is required")


def _products(raw, errors):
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
        if opts.pop("enabled", True) is False:
            continue
        if name == "sea_ice":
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
        if kind in ("csv", "erddap") and isinstance(position.get("columns"), dict):
            _need(position["columns"], "position.columns", ["time", "latitude", "longitude"], errors)
    _need(output, "output", ["root"], errors)
    if isinstance(output["influx"], dict) and output["influx"].get("enabled"):
        _need(output["influx"], "output.influx", ["url", "org"], errors)
    products = _products(raw.get("products"), errors)
    if errors:
        raise ConfigError("\n".join("- " + e for e in errors))
    return Config(voyage=voyage, position=position, output=output, products=products, accounts=cfg["accounts"],
                  metadata=cfg["metadata"], skip_voyages=[str(v) for v in (cfg["skip_voyages"] or [])],
                  state_file=os.path.expanduser(cfg["state_file"]), cache_dir=os.path.expanduser(cfg["cache_dir"]))
