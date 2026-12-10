"""Verify ``X-RestoreHub-Signature`` headers on widget webhook deliveries.

Header format: ``t=<unix seconds>,v1=<hex HMAC-SHA256(secret, f"{t}.{raw_body}")>``.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from typing import Any

from ._errors import RestoreHubError

SIGNATURE_HEADER = "X-RestoreHub-Signature"
EVENT_HEADER = "X-RestoreHub-Event"
DELIVERY_HEADER = "X-RestoreHub-Delivery"
DEFAULT_TOLERANCE = 300


class WebhookVerificationError(RestoreHubError):
    pass


def sign(payload: bytes | str, secret: str, timestamp: int | None = None) -> str:
    """Build a signature header value. Useful in tests."""
    t = int(time.time()) if timestamp is None else timestamp
    raw = payload.encode() if isinstance(payload, str) else payload
    mac = hmac.new(secret.encode(), f"{t}.".encode() + raw, hashlib.sha256).hexdigest()
    return f"t={t},v1={mac}"


def verify(
    payload: bytes | str,
    header: str | None,
    secret: str,
    *,
    tolerance: int = DEFAULT_TOLERANCE,
    now: int | None = None,
) -> None:
    """Raise WebhookVerificationError unless ``header`` is a valid, fresh signature of ``payload``.

    Always pass the raw request body, never re-serialized JSON.
    """
    if not header:
        raise WebhookVerificationError("Missing signature header")
    t: int | None = None
    sigs: list[str] = []
    for part in header.split(","):
        k, _, v = part.strip().partition("=")
        if k == "t":
            try:
                t = int(v)
            except ValueError:
                raise WebhookVerificationError("Malformed signature timestamp") from None
        elif k == "v1":
            sigs.append(v)
    if t is None or not sigs:
        raise WebhookVerificationError("Malformed signature header")
    current = int(time.time()) if now is None else now
    if tolerance > 0 and abs(current - t) > tolerance:
        raise WebhookVerificationError("Signature timestamp outside tolerance")
    raw = payload.encode() if isinstance(payload, str) else payload
    expected = hmac.new(secret.encode(), f"{t}.".encode() + raw, hashlib.sha256).hexdigest()
    if not any(hmac.compare_digest(expected, s) for s in sigs):
        raise WebhookVerificationError("Signature mismatch")


def construct_event(
    payload: bytes | str, header: str | None, secret: str, *, tolerance: int = DEFAULT_TOLERANCE
) -> dict[str, Any]:
    """Verify, then parse the JSON body."""
    verify(payload, header, secret, tolerance=tolerance)
    event: dict[str, Any] = json.loads(payload)
    return event
