import datetime as dt

import pytest
import requests

from free_underway_data.voyage import current_voyage, resolve_voyage


URL = "https://openvdm.example/api/warehouse/getCruiseID"


class JsonResp:
    def __init__(self, text, status=200):
        self.text, self.status_code = text, status

    def json(self):
        import json
        return json.loads(self.text)

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f'HTTP {self.status_code}')


def test_current_voyage_reads_the_cruise_id_object():
    get = lambda url, timeout: JsonResp('{"cruiseID":"123456789"}')
    assert current_voyage(URL, get=get) == '123456789'


@pytest.mark.parametrize('answer', ['"123456789"', '{"cruiseID":""}', '{"cruiseID":"a/b"}', '{"cruise":"x"}', 'not json',
                                    '{"cruiseID":null}', '{"cruiseID":123}'])
def test_current_voyage_refuses_an_answer_that_is_not_a_voyage_id(answer):
    get = lambda url, timeout: JsonResp(answer)
    with pytest.raises(RuntimeError):
        current_voyage(URL, get=get)


NOW = dt.datetime(2026, 11, 27, 19, 45, tzinfo=dt.timezone.utc)


class Done:
    def __init__(self, out, rc=0):
        self.stdout, self.returncode = out, rc


def test_fixed_voyage():
    assert resolve_voyage({"source": "fixed", "id": "V1_2026"}, NOW) == "V1_2026"


def test_date_voyage_is_the_utc_day():
    assert resolve_voyage({"source": "date"}, NOW) == "20261127"


def test_command_voyage_uses_stdout_and_validates_it():
    assert resolve_voyage({"source": "command", "run": "x"}, NOW, run=lambda *a, **k: Done("  V9\n")) == "V9"
    with pytest.raises(RuntimeError, match="not a voyage ID"):
        resolve_voyage({"source": "command", "run": "x"}, NOW, run=lambda *a, **k: Done("../etc\n"))
    with pytest.raises(RuntimeError, match="exit"):
        resolve_voyage({"source": "command", "run": "x"}, NOW, run=lambda *a, **k: Done("", 3))


def test_a_fixed_id_that_is_not_a_voyage_id_is_refused():
    with pytest.raises(RuntimeError, match="not a voyage ID"):
        resolve_voyage({"source": "fixed", "id": "a/b"}, NOW)


def test_a_voyage_command_that_takes_longer_than_30_s_is_a_clean_failure_not_a_traceback():
    import subprocess

    def too_slow(cmd, **kwargs):
        assert kwargs["timeout"] == 30 and cmd == "sleep 35"
        raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])

    with pytest.raises(RuntimeError, match=r"voyage command timed out after 30 s"):
        resolve_voyage({"source": "command", "run": "sleep 35"}, NOW, run=too_slow)
