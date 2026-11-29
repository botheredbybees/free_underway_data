"""A minimal output, `jsonl`, used to teach docs/sops/add-an-output.md.

After each run it writes one file per product for the UTC day of the run, `jsonl/<name>_<date>.jsonl`, with one JSON object per
CSV row. It reads the CSV files and never changes them; the files can be rebuilt from the CSV files at any time.
"""
import json
import os

from free_underway_data.registry import FILES
from free_underway_data.util import read_csv_rows
from free_underway_data.writer import day_file


def json_line(row):
    """One CSV row as one JSON object. Values stay the text the CSV holds; an empty field (no value) is null."""
    return json.dumps({column: (value if value != '' else None) for column, value in row.items()})


def write_day(folder, subproduct, now):
    """Rebuild the jsonl file of one product for the UTC day of `now` from its CSV file. The path written, or None when there is no CSV yet."""
    source = day_file(folder, subproduct, now)
    if not os.path.exists(source):
        return None
    with open(source, newline='') as f:
        rows = read_csv_rows(f)                       # a half-written line is left out, as in the other outputs
    path = os.path.join(folder, 'jsonl', os.path.basename(source)[:-len('.csv')] + '.jsonl')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w') as f:
        f.write(''.join(json_line(row) + '\n' for row in rows))
    os.replace(tmp, path)                             # never a half-written jsonl file
    return path


def build_after_run(cfg, voyage, names, now):
    """Called by the command after a run. Never raises: 'ok: N file(s)' or 'error: why'."""
    try:
        folder = os.path.join(cfg.output['root'], voyage, cfg.output['folder'])
        wanted = [sub for sub in FILES if sub in names or sub.removesuffix('_levels') in names]
        paths = [path for sub in wanted if (path := write_day(folder, sub, now))]
        return f'ok: {len(paths)} file(s)'
    except Exception as e:
        return f'error: {type(e).__name__}: {e}'
