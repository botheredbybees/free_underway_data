from .util import fnum


COMMON = ['run_time_utc', 'ship_time_utc', 'ship_latitude', 'ship_longitude']


def common_fields(now, pos):
    t, lat, lon = pos
    return {'run_time_utc': now.strftime('%Y-%m-%dT%H:%M:%SZ'), 'ship_time_utc': t.strftime('%Y-%m-%dT%H:%M:%SZ'),
            'ship_latitude': fnum(lat, 5), 'ship_longitude': fnum(lon, 5)}
