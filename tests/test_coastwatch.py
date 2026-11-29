import datetime as dt

import pytest

from free_underway_data.errors import ProductError
from free_underway_data.sources.coastwatch import SST_COLUMNS, fetch_ocean_colour, fetch_sst


UTC = dt.timezone.utc


NOW = dt.datetime(2026, 11, 27, 19, 45, tzinfo=UTC)


POS = (dt.datetime(2026, 11, 27, 19, 18, tzinfo=UTC), -43.26912, 147.56167)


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


SST_CSV = ('time,latitude,longitude,analysed_sst,sea_ice_fraction\nUTC,degrees_north,degrees_east,degree_C,1\n'
           '2026-11-24T09:00:00Z,-43.27,147.56,15.5,NaN\n2026-11-24T09:00:00Z,-43.28,147.57,15.3,NaN\n')


def test_fetch_sst_mur_row():
    net = FakeNet([('jplMURSST41', SST_CSV)])
    [(sub, cols, row)] = fetch_sst(NOW, POS, net)
    assert sub == 'sst_mur' and cols == SST_COLUMNS
    assert row['sst_degC'] == '15.5' and row['sst_box_mean_degC'] == '15.4' and row['sea_ice_fraction'] == ''
    assert row['product_valid_time_utc'] == '2026-11-24T09:00:00Z' and row['product_age_days'] == '3.45'
    assert row['ship_latitude'] == '-43.26912'


def test_fetch_sst_mur_refuses_kelvin():
    net = FakeNet([('jplMURSST41', SST_CSV.replace('degree_C', 'K'))])
    with pytest.raises(ProductError, match='units'):
        fetch_sst(NOW, POS, net)


def test_fetch_chlorophyll_noaa_keeps_cloud_gaps_empty():
    csv_text = ('time,altitude,latitude,longitude,chlor_a\nUTC,m,degrees_north,degrees_east,mg m-3\n'
                '2026-11-16T12:00:00Z,0.0,-43.27,147.56,NaN\n2026-11-16T12:00:00Z,0.0,-43.30,147.60,0.5\n')
    [(sub, _, row)] = fetch_ocean_colour(NOW, POS, FakeNet([('noaacwN20VIIRSchlaDaily', csv_text)]))
    assert sub == 'chlorophyll_noaa20'
    assert row['chlor_a_mg_m3'] == '' and row['chlor_a_box_mean_mg_m3'] == '0.5' and row['chlor_a_box_valid_fraction'] == '0.5'
    assert row['product_age_days'] == '11.32'


def test_the_sst_query_box_is_exactly_plus_and_minus_0_05_degrees_round_the_ship():
    from urllib.parse import unquote
    net = FakeNet([('jplMURSST41', SST_CSV)])
    fetch_sst(NOW, POS, net)                                  # ship at -43.26912, 147.56167
    q = unquote(net.urls[0])
    sel = '[(last)][(-43.319):(-43.219)][(147.512):(147.612)]'
    assert q.endswith(f'?analysed_sst{sel},sea_ice_fraction{sel}'), q


def test_the_chlorophyll_query_box_is_exactly_plus_and_minus_0_1_degrees_round_the_ship():
    from urllib.parse import unquote
    csv_text = ('time,altitude,latitude,longitude,chlor_a\nUTC,m,degrees_north,degrees_east,mg m-3\n'
                '2026-11-16T12:00:00Z,0.0,-43.27,147.56,0.4\n')
    net = FakeNet([('noaacwN20VIIRSchlaDaily', csv_text)])
    fetch_ocean_colour(NOW, POS, net)
    assert unquote(net.urls[0]).endswith('?chlor_a[(last)][(0.0)][(-43.369):(-43.169)][(147.462):(147.662)]'), net.urls[0]


CHL_CSV = ('time,altitude,latitude,longitude,chlor_a\nUTC,m,degrees_north,degrees_east,mg m^-3\n'
           '2026-11-16T12:00:00Z,0.0,-43.27,147.56,0.4\n')


def test_the_chlorophyll_query_goes_to_the_new_coastwatch_host_and_dataset():
    net = FakeNet([('noaacwN20VIIRSchlaDaily', CHL_CSV)])
    [(_, _, row)] = fetch_ocean_colour(NOW, POS, net)
    assert net.urls[0].startswith('https://coastwatch.noaa.gov/erddap/griddap/noaacwN20VIIRSchlaDaily.csv?chlor_a'), net.urls[0]
    assert row['source'] == 'NOAA CoastWatch ERDDAP noaacwN20VIIRSchlaDaily (VIIRS NOAA-20 NRT)'


def test_mur_stays_on_the_pfeg_host():
    net = FakeNet([('jplMURSST41', SST_CSV)])
    fetch_sst(NOW, POS, net)
    assert net.urls[0].startswith('https://coastwatch.pfeg.noaa.gov/erddap/griddap/jplMURSST41.csv?')


@pytest.mark.parametrize('unit', ['mg m^-3', 'mg m-3', 'mg/m3', 'mg/m^3', 'mg m^-3 ', 'mg.m-3', 'mg*m^-3', 'MG M-3', 'mg  m^-3'])
def test_chlorophyll_accepts_the_units_the_server_and_the_old_tests_write(unit):
    [(_, _, row)] = fetch_ocean_colour(NOW, POS, FakeNet([('noaacwN20VIIRSchlaDaily', CHL_CSV.replace('mg m^-3', unit))]))
    assert row['chlor_a_mg_m3'] == '0.4'


@pytest.mark.parametrize('unit', ['ug/L', 'ug L-1', 'mg/L', 'mol m-3', 'mg m-2', 'mg/m2', 'K', 'kelvin', '',
                                  'mg m^3', 'mg m3', 'mgm3', 'mg/m^-3'])      # a positive exponent is a different unit
def test_chlorophyll_refuses_an_unexpected_unit(unit):
    net = FakeNet([('noaacwN20VIIRSchlaDaily', CHL_CSV.replace('mg m^-3', unit))])
    with pytest.raises(ProductError, match='units'):
        fetch_ocean_colour(NOW, POS, net)
