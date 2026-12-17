"""Outbound calls: timeout on every call, retry with backoff for idempotent calls, circuit breaker."""
import time

import httpx

from . import context
from .config import HTTP_TIMEOUT, service_url
from .errors import AppError
from .metrics import L, circuit_open, dependency_failures

_breakers: dict = {}


class Breaker:
    def __init__(self, target, threshold=5, reset_after=20):
        self.target, self.threshold, self.reset_after = target, threshold, reset_after
        self.failures, self.opened_at = 0, 0.0

    def allow(self):
        if self.failures < self.threshold:
            return True
        if time.time() - self.opened_at > self.reset_after:   # half-open
            return True
        return False

    def ok(self):
        self.failures = 0
        circuit_open.labels(**L(target=self.target)).set(0)

    def fail(self):
        self.failures += 1
        dependency_failures.labels(**L(target=self.target)).inc()
        if self.failures >= self.threshold:
            self.opened_at = time.time()
            circuit_open.labels(**L(target=self.target)).set(1)


def call(target: str, method: str, path: str, json=None, params=None, auth: str | None = None, retries: int | None = None):
    b = _breakers.setdefault(target, Breaker(target))
    if not b.allow():
        raise AppError("DEP_UNAVAILABLE", f"{target} unavailable (circuit open)", 503)
    headers = {"x-correlation-id": context.correlation_id.get()}
    a = auth if auth is not None else context.auth_header.get()
    if a:
        headers["authorization"] = a
    idempotent = method.upper() in ("GET", "PUT", "DELETE")
    attempts = (retries if retries is not None else (3 if idempotent else 1))
    last = None
    for i in range(attempts):
        try:
            r = httpx.request(method, service_url(target) + path, json=json, params=params, headers=headers,
                              timeout=HTTP_TIMEOUT)
            if r.status_code >= 500:
                raise httpx.HTTPStatusError("5xx", request=r.request, response=r)
            b.ok()
            if r.status_code >= 400:
                try:
                    err = r.json()["error"]
                    raise AppError(err["code"], err["message"], r.status_code)
                except (KeyError, ValueError):
                    raise AppError("DEP_ERROR", f"{target} returned {r.status_code}", r.status_code)
            return r.json() if r.content else None
        except AppError:
            raise
        except httpx.TimeoutException as e:
            last = ("DEP_TIMEOUT", e)
        except Exception as e:
            last = ("DEP_UNAVAILABLE", e)
        b.fail()
        if i < attempts - 1:
            time.sleep(0.2 * (2 ** i))
    raise AppError(last[0], f"{target} call failed", 503 if last[0] == "DEP_UNAVAILABLE" else 504)
