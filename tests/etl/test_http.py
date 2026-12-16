import email.message
import http.client
import io
import json
import urllib.error
from collections.abc import Mapping
from typing import Any

import pytest

from src.etl.http import FetchError, UrllibJsonFetcher


def _http_error(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        "http://x", code, "err", email.message.Message(), None
    )


def _fake_urlopen(responses: list[Any]):
    calls: list[str] = []

    def urlopen(url: str, timeout: float) -> io.BytesIO:
        calls.append(url)
        item = responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return io.BytesIO(json.dumps(item).encode())

    return urlopen, calls


def test_retries_5xx_then_succeeds(monkeypatch: pytest.MonkeyPatch):
    urlopen, calls = _fake_urlopen([_http_error(503), {"value": []}])
    sleeps: list[float] = []
    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    fetcher = UrllibJsonFetcher(retries=3, backoff=0.5, sleep=sleeps.append)
    assert fetcher.get_json("http://x/IND", {"$top": "1"}) == {"value": []}
    assert len(calls) == 2
    assert sleeps == [0.5]


def test_404_is_not_retried(monkeypatch: pytest.MonkeyPatch):
    urlopen, calls = _fake_urlopen([_http_error(404)])
    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    with pytest.raises(FetchError, match="HTTP 404"):
        UrllibJsonFetcher(sleep=lambda _: None).get_json("http://x/NOPE", {})
    assert len(calls) == 1


def test_gives_up_after_retries(monkeypatch: pytest.MonkeyPatch):
    urlopen, calls = _fake_urlopen([_http_error(500)] * 3)
    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    with pytest.raises(FetchError):
        UrllibJsonFetcher(retries=2, sleep=lambda _: None).get_json("http://x/IND", {})
    assert len(calls) == 3


def test_query_params_are_encoded(monkeypatch: pytest.MonkeyPatch):
    urlopen, calls = _fake_urlopen([{"value": []}])
    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    params: Mapping[str, str] = {"$top": "500", "$skip": "1000"}
    UrllibJsonFetcher().get_json("http://x/IND", params)
    assert calls == ["http://x/IND?%24top=500&%24skip=1000"]


def test_truncated_body_is_retried(monkeypatch: pytest.MonkeyPatch):
    # GHO sometimes cuts a page short; http.client raises IncompleteRead, which is
    # not an OSError, so it used to escape and fail the whole run.
    truncated = http.client.IncompleteRead(b"[{", 170000)
    urlopen, calls = _fake_urlopen([truncated, {"value": []}])
    sleeps: list[float] = []
    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    fetcher = UrllibJsonFetcher(retries=3, backoff=0.5, sleep=sleeps.append)
    assert fetcher.get_json("http://x/IND", {}) == {"value": []}
    assert len(calls) == 2
    assert sleeps == [0.5]


def test_source_url_is_logged(monkeypatch, capsys):
    urlopen, _ = _fake_urlopen([{"value": []}])
    monkeypatch.setattr("urllib.request.urlopen", urlopen)

    UrllibJsonFetcher().get_json("https://api.test/IND", {})

    output = capsys.readouterr().out

    assert "Fetching source: https://api.test/IND" in output
    assert "Successfully fetched" in output
    assert "bytes from https://api.test/IND" in output
