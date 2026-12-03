from .util import fnum


COMMON = ['run_time_utc', 'ship_time_utc', 'ship_latitude', 'ship_longitude']


def day_bounds(now):
    """(first, last) second of the UTC day of `now`: the window of `history --valid-on-day`."""
    import datetime as dt
    start = now.astimezone(dt.timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    return start, start + dt.timedelta(days=1) - dt.timedelta(seconds=1)


def empty_day_row(name, now, pos, source, state, columns=()):
    """The row of a product that has no field valid on the sample day (`history --valid-on-day`): the ship's position and the source,
    every value empty. The run's result says so through the note; no other day is used instead."""
    if state is not None:
        state.setdefault('notes', {})[name] = f'valid-on-day: no field valid on {now:%Y-%m-%d}, row left empty'
    row = {c: '' for c in columns}
    row.update(common_fields(now, pos))
    row['source'] = source
    return row


def common_fields(now, pos):
    t, lat, lon = pos
    return {'run_time_utc': now.strftime('%Y-%m-%dT%H:%M:%SZ'), 'ship_time_utc': t.strftime('%Y-%m-%dT%H:%M:%SZ'),
            'ship_latitude': fnum(lat, 5), 'ship_longitude': fnum(lon, 5)}
