"""Typed exceptions mapped from the Restore Hub error envelope (see AGENTS.md)."""

from __future__ import annotations

from typing import Any

import httpx

PLAN_CODES = {
    "PLAN_READ_ONLY",
    "FEATURE_NOT_AVAILABLE",
    "COOLDOWN_ACTIVE",
    "PULL_COOLDOWN_ACTIVE",
}


class RestoreHubError(Exception):
    """Base class for every error raised by this SDK."""

    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        code: str | None = None,
        body: Any = None,
        headers: httpx.Headers | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code
        self.body = body
        self.headers = headers
        b = body if isinstance(body, dict) else {}
        self.details: Any = b.get("details")
        self.required_scope: str | None = b.get("requiredScope")
        self.your_scopes: list[str] | None = b.get("yourScopes")
        # Plan error envelope fields (present on plan gates, limits and cooldowns).
        self.limit: dict[str, Any] | None = b.get("limit")
        self.plan: str | None = b.get("plan")
        self.plan_source: str | None = b.get("planSource")
        self.required_plan: str | None = b.get("requiredPlan")
        self.upgrade_url: str | None = b.get("upgradeUrl")
        self.retry_after: float | None = _retry_after(b.get("retryAfter"), headers)

    def __repr__(self) -> str:
        return f"{type(self).__name__}(status={self.status!r}, code={self.code!r}, message={self.message!r})"


class APIConnectionError(RestoreHubError):
    """The request never got a response (DNS, TLS, connection reset, timeout)."""


class APITimeoutError(APIConnectionError):
    pass


class BadRequestError(RestoreHubError):  # 400
    pass


class AuthenticationError(RestoreHubError):  # 401
    pass


class PermissionDeniedError(RestoreHubError):  # 403 (missing scope)
    pass


class PlanError(PermissionDeniedError):
    """403 plan/limit gate: see ``plan``, ``required_plan``, ``limit`` and ``upgrade_url``."""


class NotFoundError(RestoreHubError):  # 404
    pass


class ConflictError(RestoreHubError):  # 409
    pass


class RateLimitError(RestoreHubError):
    """429 rate limit or cooldown. ``retry_after`` holds the seconds to wait."""


class InternalServerError(RestoreHubError):  # 5xx
    pass


def _retry_after(value: Any, headers: httpx.Headers | None) -> float | None:
    if value is None and headers is not None:
        value = headers.get("retry-after")
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def error_from_response(response: httpx.Response) -> RestoreHubError:
    try:
        body: Any = response.json()
    except ValueError:
        body = response.text
    b = body if isinstance(body, dict) else {}
    message = str(b.get("error") or b.get("message") or f"HTTP {response.status_code}")
    code = b.get("code")
    s = response.status_code
    cls: type[RestoreHubError]
    if s == 400:
        cls = BadRequestError
    elif s == 401:
        cls = AuthenticationError
    elif s == 403:
        is_plan = (
            "requiredPlan" in b
            or "upgradeUrl" in b
            or "plan" in b
            or code in PLAN_CODES
            or str(code or "").startswith("MAX_")
        )
        cls = PlanError if is_plan else PermissionDeniedError
    elif s == 404:
        cls = NotFoundError
    elif s == 409:
        cls = ConflictError
    elif s == 429:
        cls = RateLimitError
    elif s >= 500:
        cls = InternalServerError
    else:
        cls = RestoreHubError
    return cls(message, status=s, code=code, body=body, headers=response.headers)
