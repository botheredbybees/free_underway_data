"""`check` probes each source's server. A slow answer must not be reported as a dead server."""
import requests

from free_underway_data import cli


class Ok:
    def raise_for_status(self):
        return None


def test_a_server_that_answers_is_ok(monkeypatch):
    monkeypatch.setattr(requests, "head", lambda url, timeout, allow_redirects: Ok())
    assert cli.probe_sources(["sst_mur"]) == {"sst_mur": "ok"}


def test_a_slow_answer_is_reported_as_slow_not_as_unreachable(monkeypatch):
    def slow(url, timeout, allow_redirects):
        raise requests.Timeout("read timed out")
    monkeypatch.setattr(requests, "head", slow)
    text = cli.probe_sources(["sst_mur"])["sst_mur"]
    assert "no answer within" in text and "try again" in text and "unreachable" not in text


def test_a_refused_connection_is_unreachable(monkeypatch):
    def refused(url, timeout, allow_redirects):
        raise requests.ConnectionError("refused")
    monkeypatch.setattr(requests, "head", refused)
    assert cli.probe_sources(["sst_mur"]) == {"sst_mur": "unreachable: ConnectionError"}


def test_the_probe_waits_long_enough_for_a_slow_link(monkeypatch):
    seen = {}

    def spy(url, timeout, allow_redirects):
        seen["timeout"] = timeout
        return Ok()
    monkeypatch.setattr(requests, "head", spy)
    cli.probe_sources(["sst_mur"])
    assert seen["timeout"] >= 20
