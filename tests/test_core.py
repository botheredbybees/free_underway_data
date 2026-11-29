import pytest
import requests

from free_underway_data.errors import ProductError
from free_underway_data.net import Net, erddap_url, parse_erddap_csv
from free_underway_data.util import box_stats, fnum, haversine_km


def test_fnum_blank_for_missing_and_trims_zeros():
    assert fnum(None) == '' and fnum(float('nan')) == '' and fnum(float('inf')) == ''
    assert fnum(1.5, 3) == '1.5' and fnum(2.0, 3) == '2' and fnum(-43.26912, 5) == '-43.26912'
    assert fnum(100, 0) == '100'


def test_haversine_one_degree_of_latitude():
    assert haversine_km(-43.0, 147.0, -44.0, 147.0) == pytest.approx(111.2, abs=0.2)


def test_parse_erddap_csv_reads_units_and_nan():
    cols, units, rows = parse_erddap_csv('time,latitude,v\nUTC,degrees_north,degree_C\n2026-11-24T09:00:00Z,-43.2,NaN\n'
                                             '2026-11-24T09:00:00Z,-43.3,15.5\nbroken\n')
    assert cols == ['time', 'latitude', 'v'] and units['v'] == 'degree_C'
    assert [r['v'] for r in rows] == [None, '15.5']


def test_erddap_url_encodes_what_tomcat_rejects():
    url = erddap_url('https://x/erddap', 'ds', 'tabledap', 'a,b&time>=2026-01-01T00:00:00Z&p="1"&c[(last)]')
    assert '[' not in url and ']' not in url and '>' not in url and '"' not in url
    assert url.startswith('https://x/erddap/tabledap/ds.csv?a,b&time%3E=2026-01-01T00:00:00Z')


def test_box_stats_nearest_mean_and_valid_fraction():
    rows = [{'latitude': '-43.0', 'longitude': '147.0', 'v': '1'}, {'latitude': '-43.1', 'longitude': '147.0', 'v': None},
            {'latitude': '-43.2', 'longitude': '147.0', 'v': '3'}, {'latitude': '-43.3', 'longitude': '147.0', 'v': '5'}]
    near, mean, frac = box_stats(rows, 'v', -43.19, 147.0)
    assert (near, mean, frac) == (3.0, 3.0, 0.75)
    near, _, _ = box_stats(rows, 'v', -43.1, 147.0)
    assert near is None                                 # the nearest cell is missing: stays missing, not borrowed


class Resp:
    def __init__(self, status, text='ok'):
        self.status_code, self.text, self.content = status, text, text.encode()


def test_net_retries_server_errors_then_succeeds(monkeypatch):
    answers = iter([Resp(503), Resp(503), Resp(200, 'fine')])
    monkeypatch.setattr(requests, 'get', lambda url, timeout: next(answers))
    waits = []
    net = Net(sleep=waits.append)
    assert net.get('http://x').text == 'fine' and waits == [2, 4] and net.bytes == 4


def test_net_404_and_400_are_not_retried(monkeypatch):
    calls = []
    monkeypatch.setattr(requests, 'get', lambda url, timeout: calls.append(url) or Resp(404, 'no matching results'))
    with pytest.raises(ProductError, match='HTTP 404'):
        Net(sleep=lambda s: None).get('http://x')
    assert len(calls) == 1


def test_net_gives_up_after_the_retries(monkeypatch):
    monkeypatch.setattr(requests, 'get', lambda url, timeout: Resp(500))
    with pytest.raises(ProductError, match='HTTP 500'):
        Net(sleep=lambda s: None).get('http://x')


def test_net_stops_trying_a_host_that_does_not_answer(monkeypatch):
    calls = []

    def dead(url, timeout):
        calls.append(url)
        raise requests.ConnectionError('Network is unreachable')

    monkeypatch.setattr(requests, 'get', dead)
    net = Net(sleep=lambda s: None)
    with pytest.raises(ProductError, match='Network is unreachable'):
        net.get('https://dead.example/a')
    n = len(calls)
    assert n == 2                                           # one retry, then the host is given up for this run
    with pytest.raises(ProductError, match='did not answer earlier'):
        net.get('https://dead.example/b')
    assert len(calls) == n
    monkeypatch.setattr(requests, 'get', lambda url, timeout: Resp(200, 'ok'))
    assert net.get('https://other.example/c').text == 'ok'      # other hosts are unaffected


class Redirected(Resp):
    def __init__(self, final_url, hops=1, status=200, text='ok'):
        super().__init__(status, text)
        self.url = final_url
        self.history = [Resp(302) for _ in range(hops)]


def test_net_records_a_redirect_to_another_host_and_still_follows_it(monkeypatch):
    monkeypatch.setattr(requests, 'get', lambda url, timeout: Redirected('https://new.example/erddap/x.csv', text='data'))
    net = Net(sleep=lambda s: None)
    assert net.get('https://old.example/erddap/x.csv').text == 'data'          # never refused
    net.get('https://old.example/erddap/y.csv')
    assert net.redirects == [('old.example', 'new.example')]                    # once per pair


def test_net_does_not_record_a_redirect_that_stays_on_the_host(monkeypatch):
    monkeypatch.setattr(requests, 'get', lambda url, timeout: Redirected('https://old.example/other/x.csv'))
    net = Net(sleep=lambda s: None)
    net.get('https://old.example/x.csv')
    assert net.redirects == []
    monkeypatch.setattr(requests, 'get', lambda url, timeout: Resp(200, 'plain'))
    net.get('https://old.example/z.csv')
    assert net.redirects == []


def test_erddap_url_keeps_a_value_that_was_already_percent_encoded_by_the_caller():
    from free_underway_data.net import erddap_value
    assert erddap_value('a&b"c d%') == 'a%26b%22c%20d%25'
    url = erddap_url('https://x/erddap', 'ds', 'tabledap', f'a&p="{erddap_value("x&y")}"')
    assert url.endswith('?a&p=%22x%26y%22')
