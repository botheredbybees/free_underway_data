"""The `history` command: sample the past of a voyage.

The live job writes what the ship's position and the newest data say now. For a voyage that is over, the same files can be made
afterwards from a track file (one position for each hour, see docs/sops/history-past-voyages.md): for each sample time the
position is taken from the track and each product is asked for the data as it was at that time, then written in exactly the
layout of the live job. Rows made this way say `[backfilled]` at the end of their `source` text.

The files are written under a folder of its own (`--out-root`), never by default into a voyage folder. A day file that already
exists there and was not written by this command is left alone, so a run can never change what the live job wrote.
"""
import dataclasses
import datetime as dt
import fnmatch
import os
import re
import sys

from . import __version__, registry, runner
from .errors import NoPosition
from .net import Net
from .position import make_track_reader
from .state import load_state, save_state, state_lock
from .writer import day_file

SUFFIX = " [backfilled]"
EVERY_HOURS = (1, 2, 3, 4, 6, 8, 12)          # a whole number of hours in a day, or a multiple of 24
SEA_ICE_FILE = re.compile(r"asi-AMSR2-[sn]3125-(\d{8})-v5\.4\.tif$")
UTC = dt.timezone.utc


def every_is_valid(hours):
    return hours in EVERY_HOURS or (hours >= 24 and hours % 24 == 0)


def sample_times(first, last, every, at_hour):
    """The UTC times from `first` to `last` (both included) at which to sample: `every` hours apart, counted from midnight, or once
    each `every / 24` days at `at_hour` o'clock when `every` is 24 or more."""
    step = dt.timedelta(hours=every)
    t = first.replace(hour=at_hour if every >= 24 else 0, minute=0, second=0, microsecond=0)
    while t < first:
        t += step if every < 24 else dt.timedelta(days=1)
    out = []
    while t <= last:
        out.append(t)
        t += step
    return out


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def _prune_sea_ice(cache_dir, when, keep_days=7):
    """Sea ice maps are about 1 MB each and a long voyage would fill the disk: drop the ones older than the sample needs."""
    try:
        names = os.listdir(cache_dir)
    except OSError:
        return
    limit = (when - dt.timedelta(days=keep_days)).strftime("%Y%m%d")
    for name in names:
        m = SEA_ICE_FILE.search(name)
        if m and m.group(1) < limit:
            try:
                os.remove(os.path.join(cache_dir, name))
            except OSError:
                pass


def _short(result, width=70):
    return result if len(result) <= width else result[: width - 3] + "..."


def history_voyage(cfg, voyage, track_path, names, out_root, every=24, at_hour=12, date_from=None, date_to=None, dry_run=False,
                   ignore_limits=False, now=None, net=None, run=runner.run, say=print):
    """Sample one voyage. Returns 0 when every sample worked (or was left alone on purpose), 1 when something failed."""
    now = now or dt.datetime.now(UTC).replace(microsecond=0)
    try:
        reader = make_track_reader(track_path)
    except NoPosition as e:
        say(f"free-underway-data {voyage}: {e}")
        return 1
    track = reader.track
    track_span = f"{track[0][0]:%Y-%m-%d} to {track[-1][0]:%Y-%m-%d}"
    first, last = track[0][0], min(track[-1][0], now)
    if date_from:
        first = max(first, date_from)
    if date_to:
        last = min(last, date_to + dt.timedelta(days=1) - dt.timedelta(seconds=1))
    times = sample_times(first, last, every, at_hour)
    folder_name = cfg.output["folder"]
    voyage_dir = os.path.join(out_root, voyage)
    folder = os.path.join(voyage_dir, folder_name)
    state_path = os.path.join(out_root, ".history_state", f"{voyage}.json")
    cache_dir = os.path.join(out_root, ".history_cache", voyage)

    no_history = {n: registry.HISTORY_START[n] for n in names if n in registry.HISTORY_START and not ignore_limits}
    say(f"free-underway-data {voyage}: track {track_span} ({len(track)} positions), "
        + (f"asked for {first:%Y-%m-%d} to {last:%Y-%m-%d}, " if (date_from or date_to) else "")
        + f"{len(times)} sample(s) every {every} h, writing under {folder}")
    for n, start in sorted(no_history.items()):
        if times and times[-1].strftime("%Y-%m-%d") < start:
            say(f"  {n}: the provider has no data before {start}: skipped for the whole voyage")
        elif times and times[0].strftime("%Y-%m-%d") < start:
            say(f"  {n}: the provider has no data before {start}: samples before that day are skipped")
    if dry_run:
        say("  dry run: nothing fetched or written")
        return 0
    if not times:
        say("  no sample time falls inside the track")
        return 0

    os.makedirs(os.path.join(folder), exist_ok=True)
    net = net or Net()
    with state_lock(state_path) as got:
        if not got:
            say(f"free-underway-data {voyage}: another history run is already using {state_path}; nothing done")
            return 0
        state = load_state(state_path)
        done = state.setdefault("history_done", {})
        errors, skipped, wrote = {}, {}, 0
        no_position = 0
        for t in times:
            try:
                pos = reader(voyage_dir, t)
            except NoPosition:
                no_position += 1
                continue
            day = t.strftime("%Y-%m-%d")
            todo = []
            for n in names:
                if iso(t) in done.get(n, []):
                    continue
                if n in no_history and day < no_history[n]:
                    skipped[n] = skipped.get(n, 0) + 1
                    continue
                days_ours = {s[:10] for s in done.get(n, [])}
                if day not in days_ours and any(os.path.exists(day_file(folder, k, t)) for k in registry.PRODUCT_FILES.get(n, (n,))):
                    skipped[f"{n} (a file for that day is already there)"] = skipped.get(f"{n} (a file for that day is already there)", 0) + 1
                    continue
                todo.append(n)
            if not todo:
                continue
            try:
                results = run(t, voyage, out_root, todo, state, cache_dir=cache_dir, net=net, position=lambda _d, _t, p=pos: p,
                              options=cfg.products, folder_name=folder_name, as_of=every, source_suffix=SUFFIX)
            except (RuntimeError, OSError) as e:
                save_state(state_path, state)
                say(f"free-underway-data {voyage}: stopped at {t:%Y-%m-%d %H:%M}Z: {e}")
                return 1
            parts = []
            for n in todo:
                result = results.get(n, "error: no result")
                if result.startswith("ok"):
                    done.setdefault(n, []).append(iso(t))
                    wrote += 1
                    parts.append(f"{n} {result.split(' [')[0].replace(' row(s)', '')}")
                else:
                    errors.setdefault(n, []).append((iso(t), result))
                    parts.append(f"{n} {_short(result)}")
            save_state(state_path, state)
            _prune_sea_ice(cache_dir, t)
            say(f"  {t:%Y-%m-%d %H:%M}Z  " + "; ".join(parts))
            sys.stdout.flush()

    say(f"free-underway-data {voyage}: {wrote} product sample(s) written, {no_position} sample time(s) without a position, "
        f"{sum(len(v) for v in errors.values())} failed")
    for n, count in sorted(skipped.items()):
        say(f"  skipped {count} sample(s) of {n}")
    for n, items in sorted(errors.items()):
        say(f"  {n}: {len(items)} failed; first: {items[0][0]} {_short(items[0][1], 110)}")
    if errors:
        say("  Run the same command again to try the failed samples once more: the finished ones are not repeated.")
    if wrote:
        _write_marker(folder, voyage, every, at_hour, names, no_history, now)
        if cfg.output["netcdf"]:
            from .sinks import netcdf
            cfg2 = dataclasses.replace(cfg, output=dict(cfg.output, root=out_root))
            say(f"  netcdf {netcdf.build_after_run(cfg2, voyage, names, now)}")
    return 1 if errors else 0


def _write_marker(folder, voyage, every, at_hour, names, no_history, now):
    """BACKFILLED.txt in the data folder: one paragraph for each run, added to the end, so the files say what they are."""
    text = (f"{now:%Y-%m-%d} (UTC): files for voyage {voyage} made after the voyage by `free-underway-data history` "
            f"(free_underway_data {__version__}), one sample every {every} hours"
            + (f" at {at_hour:02d}:00 UTC" if every >= 24 else "") + ".\n"
            "Each sample takes the ship's position from the voyage's track and asks each product for the data as it was at that time,\n"
            "so these rows describe the data as it is now, not as the ship had it then (Argo profiles have since been quality\n"
            "controlled). Every row's `source` text ends with `[backfilled]`. Real-time delays are not imitated: a product's\n"
            "age in these rows is shorter than it was on the ship.\n")
    if no_history:
        text += "No data exists before these days, so those samples are missing: " + ", ".join(
            f"{n} (before {s})" for n, s in sorted(no_history.items())) + ".\n"
    path = os.path.join(folder, "BACKFILLED.txt")
    try:
        with open(path, "a") as f:
            f.write(text + "\n")
    except OSError:
        pass


def voyages_in(tracks):
    """[(voyage, track file)] for a track file, or for every `<voyage>.csv` in a folder (sorted)."""
    if os.path.isdir(tracks):
        return [(f[:-4], os.path.join(tracks, f)) for f in sorted(os.listdir(tracks)) if fnmatch.fnmatch(f, "*.csv")]
    return [(os.path.basename(tracks)[:-4] if tracks.endswith(".csv") else os.path.basename(tracks), tracks)]
