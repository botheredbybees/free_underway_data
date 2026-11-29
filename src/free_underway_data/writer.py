import csv
import io
import os

from .registry import FILES, readme_text


def day_file(folder, product, when):
    subdir, prefix = FILES.get(product, (product, product))
    return os.path.join(folder, subdir, f"{prefix}_{when.strftime('%Y-%m-%d')}.csv")


def _ends_in_newline(path):
    with open(path, 'rb') as f:
        f.seek(-1, os.SEEK_END)
        return f.read(1) == b'\n'


def append_rows(path, columns, rows):
    """Append rows to a CSV in one write (a full Argo profile is hundreds of rows; the share is a network drive)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    new = not os.path.exists(path) or os.path.getsize(path) == 0
    buf = io.StringIO()
    if not new and not _ends_in_newline(path):       # a half-written last line: keep it apart so our row never glues onto it
        buf.write('\n')
    w = csv.writer(buf, lineterminator='\n')
    if new:
        w.writerow(columns)
    for row in rows:
        w.writerow([row.get(c, '') for c in columns])
    with open(path, 'a', newline='') as f:
        f.write(buf.getvalue())


def append_row(path, columns, row):
    append_rows(path, columns, [row])


def write_readme(folder, product_names, influx_enabled):
    path = os.path.join(folder, 'README.txt')
    if not os.path.exists(path):
        with open(path, 'w') as f:
            f.write(readme_text(product_names, influx_enabled))
