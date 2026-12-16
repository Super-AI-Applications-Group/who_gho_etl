"""JSON over HTTP with retries, using only the standard library."""

import http.client
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Protocol


class FetchError(RuntimeError):
    """Raised when a request fails and will not be retried any further."""


class JsonFetcher(Protocol):
    def get_json(self, url: str, params: Mapping[str, str]) -> object: ...


class UrllibJsonFetcher:
    """GET a URL and decode the JSON body, retrying transient failures.

    Retries cover network errors (including a body cut short mid-transfer),
    HTTP 429 and HTTP 5xx, with exponential backoff. Other HTTP errors (for
    example 404) fail immediately.
    """

    def __init__(
        self,
        timeout: float = 30.0,
        retries: int = 3,
        backoff: float = 1.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._timeout = timeout
        self._retries = retries
        self._backoff = backoff
        self._sleep = sleep
        self.last_raw_body: bytes | None = None

    def get_json(self, url: str, params: Mapping[str, str]) -> object:
        self.last_raw_body = None
        full_url = f"{url}?{urllib.parse.urlencode(params)}" if params else url
        print(f"[{datetime.now(UTC).isoformat()}] Fetching source: {full_url}")
        attempt = 0
        while True:
            try:
                with urllib.request.urlopen(
                    full_url, timeout=self._timeout
                ) as response:
                    body = response.read()
                self.last_raw_body = body
                payload = json.loads(body)

                print(
                    f"[{datetime.now(UTC).isoformat()}] "
                    f"Successfully fetched {len(body)} bytes from {full_url}"
                )

                return payload
            except urllib.error.HTTPError as exc:
                retryable = exc.code == 429 or exc.code >= 500
                if not retryable or attempt >= self._retries:
                    raise FetchError(f"HTTP {exc.code} for {full_url}") from exc
            except (OSError, http.client.HTTPException) as exc:
                if attempt >= self._retries:
                    raise FetchError(f"network error for {full_url}: {exc}") from exc
            except json.JSONDecodeError as exc:
                raise FetchError(f"invalid JSON from {full_url}") from exc
            self._sleep(self._backoff * 2**attempt)
            attempt += 1
