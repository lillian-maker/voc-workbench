"""HTTP plumbing shared by the pull connectors: read-only guard, rate limit, and retry.

Every outbound call goes through a `Transport` callable so tests replay recorded payloads
and production uses urllib. Nothing here logs request or response bodies.
"""

from __future__ import annotations

import gzip
import json
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable, FrozenSet, Mapping, Optional, Protocol, Tuple
from urllib.parse import urlsplit


@dataclass(frozen=True)
class HttpResponse:
    status: int
    body: bytes = b""
    headers: Mapping[str, str] = field(default_factory=dict)

    def json(self) -> Any:
        raw = self.body
        if raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        return json.loads(raw.decode("utf-8")) if raw.strip() else None

    def header(self, name: str) -> Optional[str]:
        for key, value in self.headers.items():
            if key.lower() == name.lower():
                return value
        return None


class Transport(Protocol):
    def __call__(
        self, method: str, url: str, headers: Mapping[str, str], body: Optional[bytes]
    ) -> HttpResponse: ...


class ConnectorHttpError(RuntimeError):
    """The platform answered with an error that retrying did not clear."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


class ConnectorAuthError(ConnectorHttpError):
    """The stored credential was refused (401/403): the seller has to reconnect."""


class ReadOnlyViolation(PermissionError):
    """A connector tried a write call outside its allow-list."""


def urllib_transport(timeout_s: float = 30.0) -> Transport:
    def _call(method: str, url: str, headers: Mapping[str, str], body: Optional[bytes]) -> HttpResponse:
        req = urllib.request.Request(url, data=body, method=method, headers=dict(headers))
        try:
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                return HttpResponse(resp.status, resp.read(), dict(resp.headers.items()))
        except urllib.error.HTTPError as exc:
            return HttpResponse(exc.code, exc.read() or b"", dict(exc.headers.items()) if exc.headers else {})

    return _call


class ReadOnlyGuard:
    """Allows GET everywhere and POST only to the listed (host, path) pairs."""

    def __init__(self, allowed_posts: FrozenSet[Tuple[str, str]] = frozenset()) -> None:
        self.allowed_posts = allowed_posts

    def check(self, method: str, url: str) -> None:
        m = method.upper()
        if m == "GET":
            return
        parts = urlsplit(url)
        if m == "POST" and (parts.hostname or "", parts.path) in self.allowed_posts:
            return
        raise ReadOnlyViolation(f"{m} {parts.hostname}{parts.path} is not allowed for a read-only connector")


class TokenBucket:
    """Per-credential request pacing (eDesk refills at about 2 requests a second)."""

    def __init__(
        self,
        rate_per_s: float,
        capacity: float,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.rate, self.capacity = rate_per_s, capacity
        self._tokens, self._clock, self._sleep = capacity, clock, sleep
        self._last = clock()
        self._lock = threading.Lock()

    def acquire(self) -> None:
        with self._lock:
            now = self._clock()
            self._tokens = min(self.capacity, self._tokens + (now - self._last) * self.rate)
            self._last = now
            if self._tokens < 1:
                wait = (1 - self._tokens) / self.rate
                self._sleep(wait)
                self._last = self._clock()
                self._tokens = 0.0
            else:
                self._tokens -= 1


@dataclass
class ApiClient:
    """Guarded, paced HTTP client with 429/5xx backoff that honours Retry-After."""

    transport: Transport
    guard: ReadOnlyGuard
    bucket: Optional[TokenBucket] = None
    max_retries: int = 5
    base_backoff_s: float = 1.0
    max_backoff_s: float = 32.0
    sleep: Callable[[float], None] = time.sleep
    calls: int = 0

    def request(
        self,
        method: str,
        url: str,
        headers: Optional[Mapping[str, str]] = None,
        body: Optional[bytes] = None,
        *,
        ok: Tuple[int, ...] = (200,),
    ) -> HttpResponse:
        self.guard.check(method, url)
        attempt = 0
        while True:
            if self.bucket is not None:
                self.bucket.acquire()
            self.calls += 1
            resp = self.transport(method.upper(), url, dict(headers or {}), body)
            if resp.status in ok:
                return resp
            if resp.status in (401, 403):
                raise ConnectorAuthError(resp.status, f"credential refused ({resp.status})")
            retryable = resp.status == 429 or resp.status >= 500
            if not retryable or attempt >= self.max_retries:
                raise ConnectorHttpError(resp.status, f"platform returned {resp.status}")
            delay = min(self.base_backoff_s * (2**attempt), self.max_backoff_s)
            retry_after = resp.header("Retry-After")
            if retry_after and retry_after.strip().isdigit():
                delay = min(float(retry_after.strip()), self.max_backoff_s)
            self.sleep(delay)
            attempt += 1

    def get_json(self, url: str, headers: Optional[Mapping[str, str]] = None) -> Any:
        return self.request("GET", url, headers).json()
