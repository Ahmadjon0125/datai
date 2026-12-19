"""Tests for T7: ApiClient (requests.get is faked; sleep is replaced)."""
import datetime as dt

import pytest
import requests

from shipfast.api import ApiClient, ApiError


class FakeResponse:
    def __init__(self, status=200, payload=None, headers=None):
        self.status_code = status
        self._payload = payload if payload is not None else {}
        self.headers = headers or {}

    def json(self):
        return self._payload


def test_get_json_success(monkeypatch):
    seen = []

    def fake_get(url, params=None, headers=None, timeout=None):
        seen.append((url, params, headers, timeout))
        return FakeResponse(200, {"ok": True})

    monkeypatch.setattr(requests, "get", fake_get)
    client = ApiClient("http://x", "k", sleep=lambda s: None)
    assert client.get_json("/ping") == {"ok": True}
    assert seen == [("http://x/ping", None, {"X-API-Key": "k"}, 2.0)]


def test_retry_backoff_and_retry_after(monkeypatch):
    sleeps = []
    responses = [FakeResponse(503), FakeResponse(429, headers={"Retry-After": "3"}),
                 FakeResponse(200, {"v": 1})]
    idx = {"i": 0}

    def fake_get(url, params=None, headers=None, timeout=None):
        r = responses[idx["i"]]
        idx["i"] += 1
        return r

    monkeypatch.setattr(requests, "get", fake_get)
    client = ApiClient("http://x", "k", backoff=0.5, sleep=sleeps.append)
    assert client.get_json("/rates") == {"v": 1}
    # retry 0 waits backoff*2^0 = 0.5; retry 1 honours Retry-After: 3
    assert sleeps == [0.5, 3.0]


def test_exhausted_retries_raise_with_last_status(monkeypatch):
    calls = {"n": 0}

    def fake_get(url, params=None, headers=None, timeout=None):
        calls["n"] += 1
        return FakeResponse(503)

    monkeypatch.setattr(requests, "get", fake_get)
    client = ApiClient("http://x", "k", max_retries=2, sleep=lambda s: None)
    with pytest.raises(ApiError) as ei:
        client.get_json("/x")
    assert ei.value.status == 503
    assert calls["n"] == 3  # max_retries + 1 total requests


def test_timeout_gives_none_status(monkeypatch):
    def fake_get(url, params=None, headers=None, timeout=None):
        raise requests.exceptions.Timeout()

    monkeypatch.setattr(requests, "get", fake_get)
    client = ApiClient("http://x", "k", max_retries=1, sleep=lambda s: None)
    with pytest.raises(ApiError) as ei:
        client.get_json("/x")
    assert ei.value.status is None


def test_non_retryable_status_raises_at_once(monkeypatch):
    calls = {"n": 0}

    def fake_get(url, params=None, headers=None, timeout=None):
        calls["n"] += 1
        return FakeResponse(401)

    monkeypatch.setattr(requests, "get", fake_get)
    client = ApiClient("http://x", "k", sleep=lambda s: None)
    with pytest.raises(ApiError) as ei:
        client.get_json("/x")
    assert ei.value.status == 401
    assert calls["n"] == 1  # no retry


def test_get_rates_fallback_and_cache(monkeypatch):
    days_hit = []

    def fake_get(url, params=None, headers=None, timeout=None):
        day = params["date"]
        days_hit.append(day)
        if day == "2026-11-22":  # Sunday -> 404
            return FakeResponse(404)
        return FakeResponse(200, {"rates": {"UZS": 12780.0}})

    monkeypatch.setattr(requests, "get", fake_get)
    client = ApiClient("http://x", "k", sleep=lambda s: None)
    rates = client.get_rates(dt.date(2026, 11, 22))
    assert rates == {"UZS": 12780.0}
    assert days_hit == ["2026-11-22", "2026-11-21"]  # fell back one day
    client.get_rates(dt.date(2026, 11, 22))          # cached: no new request
    assert days_hit == ["2026-11-22", "2026-11-21"]


def test_get_rate_usd_no_request(monkeypatch):
    def boom(*args, **kwargs):
        raise AssertionError("must not send a request for USD")

    monkeypatch.setattr(requests, "get", boom)
    client = ApiClient("http://x", "k")
    assert client.get_rate(dt.date(2026, 11, 3), "USD") == 1.0


def test_get_all_customers(monkeypatch):
    def fake_get(url, params=None, headers=None, timeout=None):
        page = params["page"]
        return FakeResponse(200, {"items": [{"id": page}], "page": page,
                                 "next_page": page + 1 if page < 3 else None})

    monkeypatch.setattr(requests, "get", fake_get)
    client = ApiClient("http://x", "k", sleep=lambda s: None)
    assert client.get_all_customers() == [{"id": 1}, {"id": 2}, {"id": 3}]