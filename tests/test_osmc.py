"""Surface drifters (NOAA OSMC), ported from the satellite and Argo sidecar tests. Fakes only: no network."""
import datetime as dt

import pytest

from free_underway_data.errors import ProductError
from free_underway_data.sources import osmc
from free_underway_data.sources.osmc import DRIFTER_COLUMNS, fetch_drifters, position_is_consistent

UTC = dt.timezone.utc


NOW = dt.datetime(2026, 11, 27, 19, 45, tzinfo=UTC)


POS = (dt.datetime(2026, 11, 27, 19, 18, tzinfo=UTC), -43.26912, 147.56167)


def test_drifter_option_changes_the_radius(monkeypatch):
    seen = {}
    monkeypatch.setattr(osmc, "drifter_fixes_in_range",
                        lambda now, lat, lon, net, radius_km=500.0, hours=12: seen.update(radius_km=radius_km) or [])
    osmc.fetch_drifters(NOW, POS, None, state={}, options={"radius_km": 250})
    assert seen["radius_km"] == 250
class FakeResponse:
    def __init__(self, text):
        self.text = text
        self.content = text.encode()


class FakeNet:
    """Answers by the first matching fragment of the URL; records what was asked."""

    def __init__(self, answers):
        self.answers = answers
        self.urls = []
        self.bytes = 0

    def get(self, url):
        self.urls.append(url)
        for fragment, answer in self.answers:
            if fragment in url:
                if isinstance(answer, Exception):
                    raise answer
                return FakeResponse(answer)
        raise ProductError(f'unexpected URL {url}')


OSMC_HEAD = ('platform_code,platform_type,country,time,latitude,longitude,observation_depth,sst,slp\n'
             ',,,UTC,degrees_north,degrees_east,,Deg C,hPa\n')


OSMC_BOX = OSMC_HEAD + (
    '4804064,DRIFTING BUOYS,UNITED STATES,2026-11-27T17:00:00Z,-44.00,148.30,0.0,15.33,1023.0\n'
    '4804064,DRIFTING BUOYS,UNITED STATES,2026-11-27T18:00:00Z,-44.01,148.31,0.0,15.30,NaN\n'
    '7810060,DRIFTING BUOYS,UNKNOWN,2026-11-27T18:00:00Z,-47.40,150.00,0.0,9.10,1011.0\n'
    '6801826,DRIFTING BUOYS,UNITED STATES,2026-11-27T18:00:00Z,-49.50,154.00,0.0,8.0,1000.0\n'
    ',DRIFTING BUOYS,UNKNOWN,2026-11-27T18:00:00Z,-44.0,148.0,0.0,15.0,1000.0\n'
    '4804064,DRIFTING BUOYS,UNITED STATES,not-a-time,-44.0,148.0,0.0,15.0,1000.0\n')


OSMC_TRACK_4804064 = ('platform_code,time,latitude,longitude\n,UTC,degrees_north,degrees_east\n'
                      '4804064,2026-11-27T16:00:00Z,-43.99,148.29\n4804064,2026-11-27T17:00:00Z,-44.00,148.30\n'
                      '4804064,2026-11-27T18:00:00Z,-44.01,148.31\n')


OSMC_TRACK_7810060 = ('platform_code,time,latitude,longitude\n,UTC,degrees_north,degrees_east\n'
                      '7810060,2026-11-27T17:00:00Z,-47.39,149.99\n7810060,2026-11-27T18:00:00Z,-47.40,150.00\n')


DRIFT_NOW = dt.datetime(2026, 11, 27, 20, 25, tzinfo=UTC)


def drifter_net(box=OSMC_BOX, tracks=None):
    tracks = tracks or {'4804064': OSMC_TRACK_4804064, '7810060': OSMC_TRACK_7810060}
    answers = [(f'platform_code=%22{code}%22', text) for code, text in tracks.items()]
    return FakeNet(answers + [('latitude%3E=', box)])


def test_drifters_in_range_nearest_first_with_the_far_and_the_broken_rows_out():
    rows = fetch_drifters(DRIFT_NOW, POS, drifter_net(), state={})
    assert all(r[0] == 'drifters' and r[1] == DRIFTER_COLUMNS for r in rows)
    got = [(r[2]['platform_code'], r[2]['obs_time_utc']) for r in rows]
    assert got == [('4804064', '2026-11-27T17:00:00Z'), ('4804064', '2026-11-27T18:00:00Z'), ('7810060', '2026-11-27T18:00:00Z')]
    first = rows[0][2]
    assert 95 < float(first["distance_km"]) < 106 and first['obs_age_hours'] == '3.4'
    assert first['latitude'] == '-44' and first['longitude'] == '148.3' and first['sst_degC'] == '15.33'
    assert first['slp_hPa'] == '1023' and first['country'] == 'UNITED STATES' and first['observation_depth_m'] == '0'
    assert first['ship_latitude'] == '-43.26912' and first['ship_time_utc'] == '2026-11-27T19:18:00Z'
    assert first['first_seen_utc'] == '2026-11-27T20:25:00Z' and 'OSMC_flattened' in first['source']
    assert rows[1][2]['slp_hPa'] == ''                                           # NaN in the feed: empty, not a zero


def test_drifters_query_asks_only_for_drifting_buoys_in_a_box_and_a_time_window():
    net = drifter_net()
    fetch_drifters(DRIFT_NOW, POS, net, state={})
    box = net.urls[-1] if 'latitude%3E=' in net.urls[-1] else [u for u in net.urls if 'latitude%3E=' in u][0]
    assert 'osmc.noaa.gov/erddap/tabledap/OSMC_flattened.csv?' in box and 'platform_type=%22DRIFTING%20BUOYS%22' in box
    assert 'time%3E=2026-11-27T08:25:00Z' in box                                 # 12 hours back


def test_drifters_are_listed_once():
    state = {}
    first = fetch_drifters(DRIFT_NOW, POS, drifter_net(), state=state)
    assert len(first) == 3 and state['drifter_last_in_range'] == 2 and state['drifter_last_new'] == 3
    net = drifter_net()
    again = fetch_drifters(DRIFT_NOW + dt.timedelta(hours=3), POS, net, state=state)
    assert again == [] and state['drifter_last_new'] == 0 and state['drifter_last_in_range'] == 2
    assert len(net.urls) == 1                                                    # nothing new: no track queries


def test_a_404_means_no_drifter_in_range_not_an_error():
    net = FakeNet([('latitude%3E=', ProductError('HTTP 404 from https://osmc: Not Found: Your query produced no matching results'))])
    state = {}
    assert fetch_drifters(DRIFT_NOW, POS, net, state=state) == []
    assert state['drifter_last_in_range'] == 0 and state['drifter_last_new'] == 0


def test_a_server_error_is_a_product_error():
    net = FakeNet([('latitude%3E=', ProductError('osmc.noaa.gov: HTTP 503'))])
    with pytest.raises(ProductError, match='503'):
        fetch_drifters(DRIFT_NOW, POS, net, state={})


def test_a_position_that_jumps_away_from_the_drifters_own_track_is_dropped_and_noted():
    box = OSMC_HEAD + ('4804064,DRIFTING BUOYS,UNITED STATES,2026-11-27T17:00:00Z,-44.00,148.30,0.0,15.33,1023.0\n'
                       '4804064,DRIFTING BUOYS,UNITED STATES,2026-11-27T18:00:00Z,-43.50,147.80,0.0,15.30,1023.0\n')
    track = ('platform_code,time,latitude,longitude\n,UTC,degrees_north,degrees_east\n'
             '4804064,2026-11-27T16:00:00Z,-43.99,148.29\n4804064,2026-11-27T17:00:00Z,-44.00,148.30\n'
             '4804064,2026-11-27T18:00:00Z,-43.50,147.80\n4804064,2026-11-27T19:00:00Z,-44.02,148.32\n')
    state = {}
    rows = fetch_drifters(DRIFT_NOW, POS, drifter_net(box, {'4804064': track}), state=state)
    assert [r[2]['obs_time_utc'] for r in rows] == ['2026-11-27T17:00:00Z']        # the 18:00 fix is 70 km off in an hour
    assert '1 observation(s) dropped' in state['notes']['drifters']
    assert state['drifter_seen'] == ['4804064:2026-11-27T17:00:00Z']               # the dropped one is looked at again next run


def test_position_is_consistent_rules():
    t0 = dt.datetime(2026, 11, 27, 12, tzinfo=UTC)
    track = [(t0 + dt.timedelta(hours=h), -44.0 - 0.01 * h, 148.0) for h in range(-2, 3)]
    assert position_is_consistent(t0, -44.0, 148.0, track + [(t0, -44.0, 148.0)])     # its own record is not a neighbour
    assert position_is_consistent(t0, -44.0, 148.0, [])                            # nothing to compare with: passes
    assert not position_is_consistent(t0, -43.0, 147.0, track)                      # 140 km from every neighbour
    one_bad_neighbour = track[:2] + [(t0 + dt.timedelta(hours=1), -40.0, 140.0)]
    assert position_is_consistent(t0, -44.0, 148.0, one_bad_neighbour)              # a good fix next to an outlier stays


def test_an_impossible_temperature_or_pressure_is_left_empty_but_the_position_is_kept():
    box = OSMC_HEAD + '4804064,DRIFTING BUOYS,UNITED STATES,2026-11-27T18:00:00Z,-44.01,148.31,0.0,99.9,2000.0\n'
    [(_, _, row)] = fetch_drifters(DRIFT_NOW, POS, drifter_net(box), state={})
    assert row['sst_degC'] == '' and row['slp_hPa'] == '' and row['latitude'] == '-44.01'


def test_a_drifter_that_cannot_be_checked_is_tried_again_next_run():
    state = {}
    net = FakeNet([('platform_code=%224804064%22', ProductError('osmc.noaa.gov: HTTP 503')),
                   ('platform_code=%227810060%22', OSMC_TRACK_7810060), ('latitude%3E=', OSMC_BOX)])
    rows = fetch_drifters(DRIFT_NOW, POS, net, state=state)
    assert {r[2]['platform_code'] for r in rows} == {'7810060'} and all('4804064' not in s for s in state['drifter_seen'])
    again = fetch_drifters(DRIFT_NOW + dt.timedelta(hours=3), POS, drifter_net(), state=state)
    assert {r[2]['platform_code'] for r in again} == {'4804064'}


def test_a_failure_part_way_through_the_drifter_loop_leaves_the_state_unchanged(monkeypatch):
    from free_underway_data.sources import osmc
    calls = []

    def boom_on_second(when, lat, lon, track, **kw):
        calls.append(when)
        if len(calls) == 2:
            raise RuntimeError('unexpected problem on the second fix')
        return True
    monkeypatch.setattr(osmc, 'position_is_consistent', boom_on_second)
    state = {'drifter_seen': ['old:1']}
    with pytest.raises(RuntimeError):
        fetch_drifters(DRIFT_NOW, POS, drifter_net(), state=state)
    assert state['drifter_seen'] == ['old:1'] and 'drifter_last_new' not in state and 'drifter_last_in_range' not in state
    monkeypatch.undo()
    rows = fetch_drifters(DRIFT_NOW, POS, drifter_net(), state=state)
    assert len(rows) == 3 and len(state['drifter_seen']) == 4 and state['drifter_last_new'] == 3


# --- the search box near the poles (final review I8) -----------------------------------------------------------------

import re
import urllib.parse


class DrifterBoxNet(FakeNet):
    """Answers a drifter query only with the rows inside its latitude and longitude bounds, as the real ERDDAP does."""

    def __init__(self, rows):
        super().__init__([])
        self.rows = rows

    def get(self, url):
        q = urllib.parse.unquote(url)
        box = re.search(r'latitude>=(-?[\d.]+)&latitude<=(-?[\d.]+)&longitude>=(-?[\d.]+)&longitude<=(-?[\d.]+)', q)
        self.urls.append(url)
        lat_lo, lat_hi, lon_lo, lon_hi = (float(x) for x in box.groups())
        keep = [r for r in self.rows if lat_lo <= float(r['latitude']) <= lat_hi and lon_lo <= float(r['longitude']) <= lon_hi]
        if not keep:
            raise ProductError('HTTP 404 from x: Not Found: Your query produced no matching results')
        return FakeResponse(OSMC_HEAD + ''.join(
            f"{r['platform_code']},DRIFTING BUOYS,X,2026-11-27T18:00:00Z,{r['latitude']},{r['longitude']},0.0,-1.5,1000.0\n"
            for r in keep))


@pytest.mark.parametrize('lat,far', [(88.0, (89.5, 150.0)), (89.9, (89.5, 150.0)), (-89.9, (-89.5, -150.0))])
def test_drifters_near_a_pole_find_a_fix_150_degrees_of_longitude_away_that_is_inside_the_radius(lat, far):
    net = DrifterBoxNet([{'platform_code': '9000001', 'latitude': str(far[0]), 'longitude': str(far[1])}])
    got = osmc.drifter_fixes_in_range(DRIFT_NOW, lat, 0.0, net)
    assert [r['platform_code'] for r in got] == ['9000001'] and got[0]['distance_km'] <= 500


def test_the_polar_drifter_search_asks_for_the_whole_longitude_range_and_a_lower_latitude_does_not():
    net = DrifterBoxNet([])
    osmc.drifter_fixes_in_range(DRIFT_NOW, 88.0, 0.0, net)
    assert len(net.urls) == 1 and 'longitude>=-180.000&longitude<=180.000' in urllib.parse.unquote(net.urls[0])
    net = DrifterBoxNet([])
    osmc.drifter_fixes_in_range(DRIFT_NOW, -45.0, 150.0, net)
    q = urllib.parse.unquote(net.urls[0])
    assert 'latitude>=-49.496&latitude<=-40.504&longitude>=143.641&longitude<=156.359' in q and '-180' not in q


@pytest.mark.parametrize('lat,full', [(-70.0, False), (80.0, False), (84.9, False), (85.1, True), (-85.1, True)])
def test_the_whole_longitude_range_starts_where_the_500_km_circle_reaches_89_5_degrees(lat, full):
    net = DrifterBoxNet([])
    osmc.drifter_fixes_in_range(DRIFT_NOW, lat, 20.0, net)
    assert ('longitude>=-180.000&longitude<=180.000' in urllib.parse.unquote(net.urls[0])) is full


def test_a_drifter_at_the_edge_of_a_500_km_circle_at_80_south_is_found():
    import urllib.parse
    from test_argo import destination

    edge = max(range(0, 3600), key=lambda i: abs(destination(-80.0, 0.0, i / 10, 499.0)[1]))     # where the circle reaches furthest in longitude
    plat, plon = destination(-80.0, 0.0, edge / 10, 499.0)
    row = {'platform_code': '1234567', 'platform_type': 'DRIFTING BUOYS', 'country': 'AU', 'time': '2026-11-27T12:00:00Z',
           'latitude': plat, 'longitude': plon, 'observation_depth': 0, 'sst': -1.0, 'slp': 990.0}

    class BoxNet:
        urls, bytes = [], 0

        def get(self, url):
            import re
            q = urllib.parse.unquote(url)
            la, lb, lo, hi = (float(x) for x in re.search(
                r'latitude>=(-?[\d.]+)&latitude<=(-?[\d.]+)&longitude>=(-?[\d.]+)&longitude<=(-?[\d.]+)', q).groups())
            if not (la <= plat <= lb and lo <= plon <= hi):
                raise ProductError('HTTP 404 from x: Not Found')
            return FakeResponse(','.join(osmc.DRIFTER_FIELDS.split(',')) + '\n' + ','.join([''] * 9) + '\n'
                                + ','.join(str(row[k]) for k in osmc.DRIFTER_FIELDS.split(',')) + '\n')

    got = osmc.drifter_fixes_in_range(NOW, -80.0, 0.0, BoxNet(), radius_km=500.0)
    assert [f['platform_code'] for f in got] == ['1234567']


def test_a_drifter_code_with_an_ampersand_and_a_quote_cannot_add_a_constraint():
    net = FakeNet([('platform_code', 'platform_code,time,latitude,longitude\n,UTC,degrees_north,degrees_east\n')])
    osmc.drifter_track('4&x"y', NOW, net)
    [url] = net.urls
    assert url.count('&') == 3 and 'platform_code=%224%26x%22y%22&time' in url, url
