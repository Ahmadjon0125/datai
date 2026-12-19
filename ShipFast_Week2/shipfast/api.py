"""T7: client for the ShipFast partner API (mock_api/server.py)."""
from __future__ import annotations

import datetime as dt
import time

import requests  # noqa: F401

# Statuses worth retrying (TASKS.md T7).
_RETRYABLE = frozenset({429, 500, 502, 503, 504})


class ApiError(Exception):
    """Raised for API failures. `status` is the HTTP status code, or None for a timeout/connection error."""

    def __init__(self, status, message=""):
        super().__init__(f"API error {status}: {message}")
        self.status = status


class ApiClient:
    def __init__(self, base_url, api_key, timeout=2.0, max_retries=4, backoff=0.5, sleep=time.sleep):
        """Keep every argument. Always wait with self.sleep (never time.sleep directly): tests replace it."""
        self.base_url = base_url
        self.api_key = api_key
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff = backoff
        self.sleep = sleep
        self._rates_cache: dict = {}

    def get_json(self, path, params=None):
        """GET base_url + path with retries. Returns the parsed JSON body."""
        url = self.base_url.rstrip("/") + "/" + path.lstrip("/")
        headers = {"X-API-Key": self.api_key}
        retries_done = 0
        last_status = None
        while True:
            try:
                response = requests.get(url, params=params, headers=headers, timeout=self.timeout)
            except (requests.exceptions.Timeout, requests.exceptions.ConnectionError):
                last_status = None
                if retries_done >= self.max_retries:
                    raise ApiError(None, "timeout or connection error") from None
                self.sleep(self.backoff * 2 ** retries_done)
                retries_done += 1
                continue
            if response.status_code == 200:
                return response.json()
            if response.status_code in _RETRYABLE:
                last_status = response.status_code
                if retries_done >= self.max_retries:
                    raise ApiError(last_status, f"status {last_status} after {retries_done + 1} attempts")
                retry_after = response.headers.get("Retry-After")
                wait = self.backoff * 2 ** retries_done
                if retry_after is not None:
                    try:
                        wait = float(retry_after)
                    except (TypeError, ValueError):
                        pass
                self.sleep(wait)
                retries_done += 1
                continue
            # Any other status (401, 404, ...): raise at once, without retrying.
            raise ApiError(response.status_code, f"unexpected status {response.status_code}")

    def get_rates(self, day: dt.date) -> dict:
        """Rates for `day` (or the closest earlier day that has rates, at most 7 days back). Cached."""
        # Accept a datetime or "YYYY-MM-DD" too, so the cache key and the URL are always a plain date.
        if isinstance(day, dt.datetime):
            day = day.date()
        elif isinstance(day, str):
            day = dt.date.fromisoformat(day.strip())
        if day in self._rates_cache:
            return self._rates_cache[day]
        for back in range(8):  # the requested day, then up to 7 days back
            candidate = day - dt.timedelta(days=back)
            try:
                data = self.get_json("/rates", params={"date": candidate.isoformat()})
            except ApiError as exc:
                if exc.status == 404:
                    continue  # no rates published that day: try the previous day
                raise
            rates = data.get("rates", {})
            self._rates_cache[day] = rates
            return rates
        raise ApiError(404, f"no rates published within 7 days of {day.isoformat()}")

    def get_rate(self, day: dt.date, currency: str) -> float:
        """Units of `currency` per 1 USD on `day`. USD is always 1.0 (no request)."""
        currency = str(currency).strip().upper()
        if currency == "USD":
            return 1.0
        return float(self.get_rates(day)[currency])

    def get_all_customers(self) -> list:
        """Every customer, following next_page until it is null."""
        customers: list = []
        page = 1
        while True:
            data = self.get_json("/customers", params={"page": page})
            customers.extend(data.get("items") or [])
            next_page = data.get("next_page")
            if next_page is None:
                return customers
            page = next_page