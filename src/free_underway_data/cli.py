"""free-underway-data: run, check, backfill, netcdf."""
import argparse
import datetime as dt
import logging
import os
import sys

import requests

from . import __version__, history, registry, runner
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


def probe_copernicus_account():
    """One line for `check`: does Copernicus Marine accept the account? The toolbox's own check; it stores no login file."""
    try:
        import copernicusmarine as cm
    except ImportError as e:
        return f"copernicusmarine is not installed in this Python: {e}"
    log = logging.getLogger("copernicusmarine")
    level = log.level
    log.setLevel(logging.CRITICAL)         # the toolbox logs its own verdict; check prints one line instead
    try:
        ok = cm.login(username=os.environ.get("COPERNICUSMARINE_SERVICE_USERNAME"),
                      password=os.environ.get("COPERNICUSMARINE_SERVICE_PASSWORD"), check_credentials_valid=True)
    except Exception as e:                 # no network, or the server is busy: not a verdict on the account
        return f"could not check the account ({type(e).__name__}: try again before worrying)"
    finally:
        log.setLevel(level)
    return "account accepted" if ok else "the account was REFUSED: the username or password in accounts.env_file is wrong (see the SOP: Credentials)"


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
    h = sub.add_parser("history", help="make the files for a past voyage from a track file of its positions")
    h.add_argument("--config", required=True)
    h.add_argument("--tracks", required=True, help="a track file (time_utc,latitude,longitude), or a folder of <voyage>.csv track files")
    h.add_argument("--out-root", required=True, help="the folder that receives <voyage>/<output.folder>/ (never the live folder by default)")
    h.add_argument("--voyage", help="one voyage ID (default: every track file in the folder, except the config's skip_voyages)")
    h.add_argument("--every", type=int, default=24, help="hours between samples: 1, 2, 3, 4, 6, 8, 12, or a multiple of 24 (default 24)")
    h.add_argument("--at-hour", type=int, default=None, help="UTC hour of the daily sample when --every is 24 or more (default 12)")
    h.add_argument("--from", dest="date_from", help="first day to sample, YYYY-MM-DD (default: the start of the track)")
    h.add_argument("--to", dest="date_to", help="last day to sample, YYYY-MM-DD (default: the end of the track)")
    h.add_argument("--products", help="comma-separated subset of the enabled products")
    h.add_argument("--dry-run", action="store_true", help="say what would be sampled; fetch and write nothing")
    h.add_argument("--influx", action="store_true",
                   help="also write each sample's points to InfluxDB (output.influx in the configuration must be enabled), "
                        "with the adjusted Argo BGC values that no CSV holds; use a new --out-root, because finished samples are not repeated")
    h.add_argument("--valid-on-day", action="store_true",
                   help="for the daily products (sea ice, MUR and OSTIA SST, chlorophyll, currents and sea level) take the field valid on the "
                        "sample's own UTC day, not the newest the ship could have had; a day with no field gives an empty row. For analysis, "
                        "not for imitating the ship (docs/sops/history-past-voyages.md)")
    h.add_argument("--ignore-history-limits", action="store_true",
                   help="try the Copernicus products also for days before their archive starts (see docs/sops/history-past-voyages.md)")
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
    if a.command == "history":
        return _history(a, cfg, names, now)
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


def _history(a, cfg, names, now):
    problems = []
    at_hour = 12 if a.at_hour is None else a.at_hour
    if not history.every_is_valid(a.every):
        problems.append(f"--every {a.every} must be 1, 2, 3, 4, 6, 8 or 12 (hours in a day), or a multiple of 24")
    if not 0 <= at_hour <= 23:
        problems.append(f"--at-hour {at_hour} must be 0 to 23")
    days = {}
    for flag, text in (("--from", a.date_from), ("--to", a.date_to)):
        if text:
            try:
                days[flag] = dt.datetime.strptime(text, "%Y-%m-%d").replace(tzinfo=dt.timezone.utc)
            except ValueError:
                problems.append(f"{flag} {text!r} must look like 2026-11-29")
    if len(days) == 2 and days["--from"] > days["--to"]:
        problems.append(f"--from {a.date_from} is later than --to {a.date_to}")
    if not os.path.exists(a.tracks):
        problems.append(f"--tracks {a.tracks!r} does not exist")
    out_root = os.path.abspath(os.path.expanduser(a.out_root))
    live_root = os.path.abspath(os.path.expanduser(cfg.output["root"]))
    if os.path.realpath(out_root) == os.path.realpath(live_root):
        problems.append(f"--out-root {a.out_root!r} is the folder the live job writes (output.root in the configuration): use a folder "
                        "of your own, and copy the files into the voyage folders afterwards (docs/sops/history-past-voyages.md)")
    influx = None
    if a.influx:
        influx = sinflux.from_config(cfg.output["influx"])
        if influx is None:
            problems.append("--influx needs output.influx.enabled: true in the configuration" if not cfg.output["influx"].get("enabled")
                            else f"--influx: the token variable {_token_name(cfg)} is not set (output.influx.token_env)")
    if problems:
        print("free-underway-data: configuration error:\n" + "\n".join(f"- {p}" for p in problems))
        return 2
    if a.every < 24 and a.at_hour is not None:
        print(f"note: --at-hour is used only when --every is 24 or more; ignored for --every {a.every}")
    pairs = history.voyages_in(a.tracks)
    if os.path.isfile(a.tracks):
        pairs = [(a.voyage or pairs[0][0], a.tracks)]
    elif a.voyage:
        pairs = [p for p in pairs if p[0] == a.voyage]
    else:
        stray = [v for v, _ in pairs if not VOYAGE_RE.fullmatch(v)]
        if stray:
            print(f"warning: left out, not named like a voyage ID (letters, digits and underscore): {', '.join(sorted(stray))}.csv")
        left_out = [v for v, _ in pairs if v in cfg.skip_voyages]
        if left_out:
            print(f"note: left out, listed under skip_voyages in the configuration (name one with --voyage to do it anyway): {', '.join(left_out)}")
        pairs = [p for p in pairs if VOYAGE_RE.fullmatch(p[0]) and p[0] not in cfg.skip_voyages]
    bad = [v for v, _ in pairs if not VOYAGE_RE.fullmatch(v)]
    if bad or not pairs:
        print("free-underway-data: configuration error:\n- " + (f"not voyage IDs (letters, digits and underscore only): {bad}" if bad
                                                                else f"no track file to do in {a.tracks!r}" + (f" for {a.voyage!r}" if a.voyage else "")))
        return 2
    if any(n in registry.NEEDS_ACCOUNT for n in names) and not os.environ.get("COPERNICUSMARINE_SERVICE_USERNAME") and not a.dry_run:
        print("warning: the Copernicus account is not set (accounts.env_file): those products will fail at every sample; "
              "leave them out with --products or fix the account file")
    code = 0
    for voyage, path in pairs:
        code = max(code, history.history_voyage(cfg, voyage, path, names, out_root, every=a.every, at_hour=at_hour,
                                                date_from=days.get("--from"), date_to=days.get("--to"), dry_run=a.dry_run,
                                                ignore_limits=a.ignore_history_limits, now=now, influx=influx,
                                                valid_on_day=a.valid_on_day))
    return code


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
    if any(n in registry.NEEDS_ACCOUNT for n in names):
        if not (os.environ.get("COPERNICUSMARINE_SERVICE_USERNAME") and os.environ.get("COPERNICUSMARINE_SERVICE_PASSWORD")):
            print("  copernicus: COPERNICUSMARINE_SERVICE_USERNAME / _PASSWORD are not set (see accounts.env_file)")
        else:
            print(f"  copernicus: {probe_copernicus_account()}")
    return status
