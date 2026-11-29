"""free-underway-data: run, check, backfill, netcdf."""
import argparse
import datetime as dt
import os
import sys

import requests

from . import __version__, registry, runner
from .accounts import load_env_file, CMEMS_ENV_PREFIXES
from .config import ConfigError, load_config
from .errors import NoPosition, NothingToDo
from .net import Net
from .position import make_position_reader
from .sinks import influx as sinflux
from .sources import argo, bremen, coastwatch, osmc
from .state import load_state, save_state, state_lock
from .util import parse_time
from .voyage import VOYAGE_RE, resolve_voyage

SOURCE_URLS = {                  # the servers the data comes from: the roots the fetchers use
    "sea_ice": bremen.BREMEN + "/", "sst_mur": coastwatch.COASTWATCH + "/", "chlorophyll_noaa20": coastwatch.CHL_SERVER + "/",
    "argo": argo.IFREMER + "/", "argo_bgc": argo.IFREMER + "/", "drifters": osmc.OSMC + "/",
}


PROBE_TIMEOUT = 20


def probe_sources(names):
    """{product: 'ok' | 'unreachable: why'} for the products whose server can be probed without an account."""
    out = {}
    for n in names:
        url = SOURCE_URLS.get(n)
        if url:
            try:
                requests.head(url, timeout=PROBE_TIMEOUT, allow_redirects=True).raise_for_status()
                out[n] = "ok"
            except requests.Timeout:
                # a ship's satellite link is sometimes slow: do not call a slow answer a dead server
                out[n] = f"no answer within {PROBE_TIMEOUT} s (slow link or busy server: try again before worrying)"
            except requests.RequestException as e:
                out[n] = f"unreachable: {type(e).__name__}"
    return out


def build_parser():
    ap = argparse.ArgumentParser(prog="free-underway-data", description=__doc__)
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="command", required=True)
    for name in ("run", "check", "backfill", "netcdf"):
        p = sub.add_parser(name)
        p.add_argument("--config", required=True)
        p.add_argument("--voyage", help="voyage ID (default: from the config's voyage source)")
        if name in ("run", "backfill"):
            p.add_argument("--dry-run", action="store_true", help="fetch and print; write no files and no state")
        if name == "run":
            p.add_argument("--now", help="UTC time to use instead of the clock, YYYY-MM-DDTHH:MM:SSZ (testing)")
        if name in ("run", "netcdf"):
            p.add_argument("--products", help="comma-separated subset of the enabled products")
    return ap


def _setup(a):
    cfg = load_config(a.config)
    prefixes = CMEMS_ENV_PREFIXES + (cfg.output["influx"].get("token_env", "INFLUX_TOKEN"),)
    if cfg.accounts.get("env_file"):
        load_env_file(os.path.expanduser(cfg.accounts["env_file"]), prefixes)
    return cfg


def _token_name(cfg):
    return cfg.output["influx"].get("token_env", "INFLUX_TOKEN")


def _names(cfg, a):
    names = list(cfg.products)
    if getattr(a, "products", None):
        wanted = [p.strip() for p in a.products.split(",") if p.strip()]
        unknown = [p for p in wanted if p not in cfg.products]
        if unknown:
            raise ConfigError(f"--products names {unknown}, which are not enabled in the config")
        names = [p for p in names if p in wanted]
    return names


def main(argv=None):
    a = build_parser().parse_args(argv)
    try:
        cfg = _setup(a)
        names = _names(cfg, a)
    except ConfigError as e:
        print(f"free-underway-data: configuration error:\n{e}")
        return 2
    try:
        now = parse_time(a.now) if getattr(a, "now", None) else dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    except ValueError:
        print("free-underway-data: configuration error:\n- --now must look like 2026-11-27T19:45:00Z")
        return 2
    if a.voyage and not VOYAGE_RE.fullmatch(a.voyage):     # the voyage ID becomes a folder name: never let it climb out of the root
        print(f"free-underway-data: configuration error:\n- --voyage {a.voyage!r} is not a voyage ID (letters, digits and underscore only)")
        return 2
    try:
        voyage = a.voyage or resolve_voyage(cfg.voyage, now)
    except (RuntimeError, requests.RequestException) as e:
        print(f"free-underway-data: nothing written: {e}")
        return 1
    if voyage in cfg.skip_voyages:
        print(f"free-underway-data {voyage}: this voyage is skipped (skip_voyages), nothing written")
        return 0
    folder = cfg.output["folder"]
    influx = sinflux.from_config(cfg.output["influx"])
    if a.command == "check":
        return _check(cfg, names, voyage, now)
    if a.command == "backfill":
        try:
            if influx is None and not a.dry_run:
                icfg = cfg.output["influx"]
                if not icfg.get("enabled"):
                    raise RuntimeError("InfluxDB output is not enabled (output.influx.enabled)")
                raise RuntimeError(f"the InfluxDB token variable {icfg.get('token_env', 'INFLUX_TOKEN')} is not set")
            print(f"free-underway-data {voyage}: " + runner.influx_backfill(voyage, cfg.output["root"], influx, a.dry_run, folder))
            return 0
        except (RuntimeError, requests.RequestException, sinflux.InfluxError) as e:
            print(f"free-underway-data: influx backfill failed: {e}")
            return 1
    if a.command == "netcdf":
        from .sinks import netcdf
        return netcdf.build_command(cfg, voyage, names, now)
    if a.dry_run:
        return _run(a, cfg, names, voyage, now, folder, influx)
    with state_lock(cfg.state_file) as got:        # cron may start a run while the last one is still going
        if not got:
            print(f"free-underway-data: another run is already using {cfg.state_file}; nothing done")
            return 0
        return _run(a, cfg, names, voyage, now, folder, influx)


def _run(a, cfg, names, voyage, now, folder, influx):
    state, net = load_state(cfg.state_file), Net()
    try:
        results = runner.run(now, voyage, cfg.output["root"], names, state, dry_run=a.dry_run, cache_dir=cfg.cache_dir, net=net,
                             position=make_position_reader(cfg.position), influx=influx, options=cfg.products,
                             folder_name=folder, influx_enabled=influx is not None)
    except NothingToDo as e:
        print(f"free-underway-data: nothing to do yet: {e}")
        return 0
    except (NoPosition, RuntimeError, requests.RequestException) as e:
        print(f"free-underway-data: nothing written: {e}")
        return 1
    if cfg.output["influx"].get("enabled") and influx is None:        # on in the config, but nothing to write with: say so
        results["influx"] = f"skipped: the token variable {_token_name(cfg)} is not set"
    wrote = any(v.startswith("ok") for k, v in results.items() if k not in ("influx", "netcdf"))
    state_lost = False
    if not a.dry_run:
        try:
            save_state(cfg.state_file, state)
        except OSError as e:               # the rows are already written; no traceback, but the exit code must show it
            state_lost = True
            print(f"warning: could not save the state file {cfg.state_file}: {e.strerror or e}; "
                  + ("the CSV files were written; " if wrote else "")
                  + "the next run may list Argo profiles and drifters again")
        if cfg.output["netcdf"]:
            from .sinks import netcdf
            results["netcdf"] = netcdf.build_after_run(cfg, voyage, names, now)
    moved = "".join(f"; warning: {old} redirected to {new}; the data source may have moved" for old, new in net.redirects)
    print(f"free-underway-data {voyage}: " + "; ".join(f"{k} {v}" for k, v in results.items()) + moved
          + f"; downloaded {net.bytes / 1024:.0f} KB (not counting the Copernicus tool)")
    return 0 if wrote and not state_lost else 1


def _check(cfg, names, voyage, now):
    print(f"free-underway-data check: voyage {voyage}, products {', '.join(names)}")
    voyage_dir = os.path.join(cfg.output["root"], voyage)
    status = 0
    if not os.path.isdir(voyage_dir):
        print(f"  voyage folder {voyage_dir}: MISSING (the job never creates it)")
    elif runner.unwritable_reason(os.path.join(voyage_dir, cfg.output["folder"])):
        print(f"  voyage folder {voyage_dir}: exists but is NOT writable")
        status = 1
    else:
        print(f"  voyage folder {voyage_dir}: exists")
    state_dir = os.path.dirname(os.path.abspath(cfg.state_file))
    if runner.unwritable_reason(state_dir):
        print(f"  state file {cfg.state_file}: its folder is NOT writable")
        status = 1
    else:
        print(f"  state file {cfg.state_file}: its folder is writable")
    try:
        t, lat, lon = make_position_reader(cfg.position)(voyage_dir, now)
        print(f"  position: {lat:.4f}, {lon:.4f} at {t:%Y-%m-%d %H:%M}Z")
    except NoPosition as e:
        print(f"  position: PROBLEM: {e}")
        status = 1
    for note in cfg.notes:
        print(f"  {note}")
    for n, s in probe_sources(names).items():
        print(f"  {n}: {s}")
    if cfg.output["influx"].get("enabled") and sinflux.from_config(cfg.output["influx"]) is None:
        print(f"  influx: the token variable {_token_name(cfg)} is not set (output.influx.token_env)")
    if any(n in registry.NEEDS_ACCOUNT for n in names) and not os.environ.get("COPERNICUSMARINE_SERVICE_USERNAME"):
        print("  copernicus: COPERNICUSMARINE_SERVICE_USERNAME / _PASSWORD are not set (see accounts.env_file)")
    return status
