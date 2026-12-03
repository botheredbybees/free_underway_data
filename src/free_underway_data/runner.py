import errno
import json
import os
import time

from . import registry
from .errors import NothingToDo, ProductError
from .net import Net
from .sinks import influx as sinflux
from .sources.bremen import CACHE_DIR
from .writer import append_rows, day_file, write_readme


def unwritable_reason(folder):
    """Why files cannot be created in `folder` (which may not exist yet), or None. Looks at the nearest folder that exists."""
    probe = folder
    while not os.path.exists(probe) and os.path.dirname(probe) != probe:
        probe = os.path.dirname(probe)
    if os.path.isdir(probe) and not os.access(probe, os.W_OK | os.X_OK):
        return os.strerror(errno.EACCES)
    return None


def run(now, voyage, out_root, products, state, dry_run=False, cache_dir=CACHE_DIR, net=None, position=None, influx=None, options=None,
        folder_name='satellite_and_argo_data', influx_enabled=False, as_of=False, source_suffix='', readme_products=None,
        valid_on_day=False, daily_suffix=None):
    """Run the products once. Returns {product: 'ok: ...' | 'error: ...'}; with an `influx` writer the rows are also sent to
    InfluxDB (result key 'influx'; a failure there is reported and does not undo the CSV rows).

    as_of (history runs only): the hours between two samples. The products then look for the data as it was at `now`, not the
    newest there is. source_suffix is added to every row's `source` text, which is how backfilled rows are marked.

    valid_on_day (history runs only): the daily products take the field valid on the UTC day of `now`, or leave the row empty; their
    rows get daily_suffix instead of source_suffix. A live run never sets it."""
    voyage_dir = os.path.join(out_root, voyage)
    if not os.path.isdir(voyage_dir):
        raise NothingToDo(f'{voyage_dir} does not exist; not creating it')
    pos = position(voyage_dir, now)
    if state.get('voyage') != voyage:          # a new voyage lists the floats in range afresh, in its own folder
        for key in ('argo_seen', 'argo_bgc_seen', 'drifter_seen'):
            state[key] = []
        state['voyage'] = voyage
    folder = os.path.join(voyage_dir, folder_name)
    problem = unwritable_reason(folder)
    if problem and not dry_run:             # stop before fetching anything: nothing could be kept
        raise RuntimeError(f'cannot write to {folder}: {problem}')
    if problem:
        print(f'warning: cannot write to {folder}: {problem} (a real run would stop here)')
    net = net or Net()
    status = state.setdefault('status', {})
    results = {}
    influx_lines = []
    for name in products:
        stamp = now.strftime('%Y-%m-%dT%H:%M:%SZ')
        started = time.monotonic()
        try:
            extra = {'as_of': as_of} if as_of else {}          # a live run calls the products exactly as before
            day_mode = bool(valid_on_day) and name in registry.DAILY_PRODUCTS
            if day_mode:
                extra['valid_on_day'] = True
            rows = registry.PRODUCTS[name](now, pos, net, cache_dir=cache_dir, state=state, options=(options or {}).get(name, {}), **extra)
        except ProductError as e:
            results[name] = f'error: {e}'
            status[name] = dict(status.get(name, {}), last_run=stamp, error=str(e)[:300],
                                seconds=round(time.monotonic() - started, 1))
            continue
        except Exception as e:             # one product's bug must not stop the others
            results[name] = f'error: {type(e).__name__}: {e}'
            status[name] = dict(status.get(name, {}), last_run=stamp, error=f'{type(e).__name__}: {e}'[:300],
                                seconds=round(time.monotonic() - started, 1))
            continue
        suffix = (daily_suffix or source_suffix) if day_mode else source_suffix
        if suffix:
            for _sub, _columns, row in rows:
                if row.get('source'):
                    row['source'] += suffix
        if influx is not None:
            influx_lines.extend(line for sub, _columns, row in rows if (line := sinflux.line_for_row(sub, row, voyage)))
        if not dry_run:
            batches = {}
            for sub, columns, row in rows:
                batches.setdefault((day_file(folder, sub, now), tuple(columns)), []).append(row)
            try:
                for (path, columns), batch in batches.items():
                    append_rows(path, list(columns), batch)
                if rows:
                    write_readme(folder, readme_products or products, influx_enabled)
            except OSError as e:
                raise RuntimeError(f'cannot write to {e.filename or folder}: {e.strerror or e}') from None
        note = state.get('notes', {}).pop(name, None)
        results[name] = f'ok: {len(rows)} row(s)' + (f' [{note}]' if note else '')
        status[name] = {'last_run': stamp, 'last_success': stamp, 'error': None,
                        'seconds': round(time.monotonic() - started, 1)}
        if dry_run:
            shown = {}
            for sub, columns, row in rows:
                shown[sub] = shown.get(sub, 0) + 1
                if shown[sub] <= 3:            # a full Argo profile is hundreds of rows
                    print(sub, json.dumps({c: row.get(c, '') for c in columns}))
            for sub, n in shown.items():
                if n > 3:
                    print(f'{sub}: ... {n - 3} more row(s)')
    if influx is not None and influx_lines:
        started = time.monotonic()
        stamp = now.strftime('%Y-%m-%dT%H:%M:%SZ')
        if dry_run:
            results['influx'] = f'{len(influx_lines)} point(s) would be written'
        else:
            try:
                results['influx'] = f'ok: {influx.write(influx_lines)} point(s)'
                status['influx'] = {'last_run': stamp, 'last_success': stamp, 'error': None,
                                    'seconds': round(time.monotonic() - started, 1)}
            except sinflux.InfluxError as e:
                results['influx'] = f'error: {e}'
                status['influx'] = dict(status.get('influx', {}), last_run=stamp, error=str(e)[:300],
                                        seconds=round(time.monotonic() - started, 1))
    return results


def influx_backfill(voyage, out_root, influx, dry_run=False, folder_name='satellite_and_argo_data'):
    """Send every sidecar CSV already in the voyage folder to InfluxDB (after a lost bucket, or for files older than the writer)."""
    folder = os.path.join(out_root, voyage, folder_name)
    lines = sinflux.backfill_lines(folder, voyage, registry.FILES)
    warning = f'; warning: {lines.malformed} malformed CSV row(s) skipped' if lines.malformed else ''
    if dry_run:
        return f'{len(lines)} point(s) from {folder} would be written' + warning
    return f'{influx.write(lines)} point(s) from {folder} written' + warning
