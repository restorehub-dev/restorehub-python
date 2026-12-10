"""HTTP transport shared by the sync and async clients: auth, retries, error mapping."""

from __future__ import annotations

import asyncio
import os
import random
import time
from collections.abc import Mapping
from typing import Any

import httpx

from ._errors import APIConnectionError, APITimeoutError, RestoreHubError, error_from_response
from ._version import __version__

DEFAULT_BASE_URL = "https://api.restorehub.net"
DEFAULT_TIMEOUT = 30.0
DEFAULT_MAX_RETRIES = 2
# Writes are not idempotent (AGENTS.md): only retry them when the server rejected the
# request outright (429). GETs are also retried on 5xx and connection errors.
_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
_RETRY_STATUSES = {500, 502, 503, 504}


def _should_retry(method: str, status: int | None) -> bool:
    if status == 429:
        return True
    return method in _SAFE_METHODS and (status is None or status in _RETRY_STATUSES)


def _backoff(attempt: int, err: RestoreHubError | None) -> float:
    if err is not None and err.retry_after is not None:
        return min(max(float(err.retry_after), 0.0), 60.0)
    return min(0.5 * 2.0**attempt, 8.0) * (0.75 + random.random() / 2)


def _clean(params: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if not params:
        return None
    out: dict[str, Any] = {}
    for k, v in params.items():
        if v is None:
            continue
        out[k] = ("true" if v else "false") if isinstance(v, bool) else v
    return out or None


def _parse(response: httpx.Response) -> Any:
    if response.status_code == 204 or not response.content:
        return None
    if "json" in response.headers.get("content-type", ""):
        return response.json()
    if response.is_redirect:
        return {"location": response.headers.get("location")}
    return response.text


class _BaseClient:
    def __init__(
        self,
        api_key: str | None,
        base_url: str | None,
        timeout: float | httpx.Timeout,
        max_retries: int,
        default_headers: Mapping[str, str] | None,
    ) -> None:
        self.api_key = api_key if api_key is not None else os.environ.get("RESTOREHUB_API_KEY")
        self.base_url = (base_url or os.environ.get("RESTOREHUB_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries
        self._headers = {"User-Agent": f"restorehub-python/{__version__}", "Accept": "application/json"}
        if self.api_key:
            self._headers["Authorization"] = f"Bearer {self.api_key}"
        self._headers.update(default_headers or {})

    def _build(
        self,
        method: str,
        path: str,
        params: Mapping[str, Any] | None,
        json: Any,
        files: Any,
        data: Any,
    ) -> dict[str, Any]:
        kw: dict[str, Any] = {"params": _clean(params)}
        if files is not None:
            kw["files"] = files
            kw["data"] = _clean(data)
        elif json is not None:
            kw["json"] = json
        return kw


class SyncTransport(_BaseClient):
    def __init__(self, *args: Any, http_client: httpx.Client | None = None) -> None:
        super().__init__(*args)
        self._http = http_client or httpx.Client(base_url=self.base_url, timeout=self.timeout)
        self._owns_http = http_client is None

    def request(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        json: Any = None,
        files: Any = None,
        data: Any = None,
    ) -> Any:
        kw = self._build(method, path, params, json, files, data)
        url = self.base_url + path
        attempt = 0
        while True:
            err: RestoreHubError
            try:
                resp = self._http.request(method, url, headers=self._headers, **kw)
            except httpx.TimeoutException as e:
                err = APITimeoutError(f"Request timed out: {e}")
                status = None
            except httpx.HTTPError as e:
                err = APIConnectionError(f"Connection error: {e}")
                status = None
            else:
                if resp.status_code < 400:
                    return _parse(resp)
                err = error_from_response(resp)
                status = resp.status_code
            if attempt >= self.max_retries or not _should_retry(method, status):
                raise err
            time.sleep(_backoff(attempt, err))
            attempt += 1

    def close(self) -> None:
        if self._owns_http:
            self._http.close()


class AsyncTransport(_BaseClient):
    def __init__(self, *args: Any, http_client: httpx.AsyncClient | None = None) -> None:
        super().__init__(*args)
        self._http = http_client or httpx.AsyncClient(base_url=self.base_url, timeout=self.timeout)
        self._owns_http = http_client is None

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        json: Any = None,
        files: Any = None,
        data: Any = None,
    ) -> Any:
        kw = self._build(method, path, params, json, files, data)
        url = self.base_url + path
        attempt = 0
        while True:
            err: RestoreHubError
            try:
                resp = await self._http.request(method, url, headers=self._headers, **kw)
            except httpx.TimeoutException as e:
                err = APITimeoutError(f"Request timed out: {e}")
                status = None
            except httpx.HTTPError as e:
                err = APIConnectionError(f"Connection error: {e}")
                status = None
            else:
                if resp.status_code < 400:
                    return _parse(resp)
                err = error_from_response(resp)
                status = resp.status_code
            if attempt >= self.max_retries or not _should_retry(method, status):
                raise err
            await asyncio.sleep(_backoff(attempt, err))
            attempt += 1

    async def aclose(self) -> None:
        if self._owns_http:
            await self._http.aclose()
