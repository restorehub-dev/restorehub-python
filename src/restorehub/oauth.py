"""Login with Restore Hub: helpers for the standard OIDC provider (sync).

Issuer ``https://api.restorehub.net/api/oauth2``; authorization code + PKCE (S256).
Each client (``rhc_...``) is bound to one Restore Hub server and ``sub`` is the Discord user id.
``verify_id_token`` needs the ``cryptography`` package: ``pip install "restorehub[oauth]"``.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time
from typing import Any
from urllib.parse import urlencode

import httpx

from ._errors import RestoreHubError

ISSUER = "https://api.restorehub.net/api/oauth2"
DISCOVERY_URL = "https://api.restorehub.net/.well-known/openid-configuration"
JWKS_URL = f"{ISSUER}/.well-known/jwks.json"

__all__ = [
    "DISCOVERY_URL",
    "ISSUER",
    "JWKS_URL",
    "IdTokenError",
    "OAuthError",
    "create_authorization_url",
    "exchange_code",
    "refresh_token",
    "userinfo",
    "verify_id_token",
]


class OAuthError(RestoreHubError):
    """The token or userinfo endpoint answered with an OAuth error (``error``, ``error_description``)."""

    def __init__(self, error: str, error_description: str | None, status: int) -> None:
        super().__init__(
            f"{error}: {error_description}" if error_description else error, status=status, code=error
        )
        self.error = error
        self.error_description = error_description


class IdTokenError(RestoreHubError):
    """An id_token failed verification."""


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64url(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def create_authorization_url(
    *,
    client_id: str,
    redirect_uri: str,
    scope: str | list[str] = "openid profile email",
    state: str | None = None,
    nonce: str | None = None,
    prompt: str | None = None,
    issuer: str = ISSUER,
) -> dict[str, str]:
    """Return ``{"url", "code_verifier", "state", "nonce"}``. Keep the last three for the callback."""
    code_verifier = secrets.token_urlsafe(32)
    state = state or secrets.token_urlsafe(32)
    nonce = nonce or secrets.token_urlsafe(32)
    params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "scope": " ".join(scope) if isinstance(scope, list) else scope,
        "state": state,
        "nonce": nonce,
        "code_challenge": _b64url(hashlib.sha256(code_verifier.encode()).digest()),
        "code_challenge_method": "S256",
    }
    if prompt:
        params["prompt"] = prompt
    return {
        "url": f"{issuer}/authorize?{urlencode(params)}",
        "code_verifier": code_verifier,
        "state": state,
        "nonce": nonce,
    }


def _json_or_raise(res: httpx.Response) -> dict[str, Any]:
    try:
        body: dict[str, Any] = res.json()
    except ValueError:
        body = {}
    if res.status_code >= 400:
        raise OAuthError(body.get("error", "server_error"), body.get("error_description"), res.status_code)
    return body


def _token(
    form: dict[str, str], client_id: str, client_secret: str | None, issuer: str, http: httpx.Client | None
) -> dict[str, Any]:
    # client_secret_post for confidential clients; public PKCE clients send only client_id.
    form = {**form, "client_id": client_id, **({"client_secret": client_secret} if client_secret else {})}
    res = (http or httpx).post(f"{issuer}/token", data=form, headers={"Accept": "application/json"})
    return _json_or_raise(res)


def exchange_code(
    *,
    client_id: str,
    code: str,
    redirect_uri: str,
    code_verifier: str,
    client_secret: str | None = None,
    issuer: str = ISSUER,
    http: httpx.Client | None = None,
) -> dict[str, Any]:
    """Exchange the callback ``code`` for tokens (``access_token``, ``id_token``, maybe ``refresh_token``)."""
    form = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "code_verifier": code_verifier,
    }
    return _token(form, client_id, client_secret, issuer, http)


def refresh_token(
    *,
    client_id: str,
    refresh_token: str,
    client_secret: str | None = None,
    issuer: str = ISSUER,
    http: httpx.Client | None = None,
) -> dict[str, Any]:
    """Trade a refresh token for a new set. The old one is revoked: store the new ``refresh_token``."""
    return _token(
        {"grant_type": "refresh_token", "refresh_token": refresh_token},
        client_id,
        client_secret,
        issuer,
        http,
    )


def userinfo(access_token: str, *, issuer: str = ISSUER, http: httpx.Client | None = None) -> dict[str, Any]:
    """Current claims for an access token (``guilds`` included with that scope)."""
    res = (http or httpx).get(
        f"{issuer}/userinfo",
        headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
    )
    return _json_or_raise(res)


_jwks_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_JWKS_TTL = 600.0


def _keys(url: str, http: httpx.Client | None, force: bool) -> list[dict[str, Any]]:
    hit = _jwks_cache.get(url)
    if hit and not force and time.time() - hit[0] < _JWKS_TTL:
        return hit[1]
    keys: list[dict[str, Any]] = _json_or_raise((http or httpx).get(url)).get("keys", [])
    _jwks_cache[url] = (time.time(), keys)
    return keys


def verify_id_token(
    id_token: str,
    *,
    client_id: str,
    nonce: str | None = None,
    jwks: dict[str, Any] | None = None,
    issuer: str = ISSUER,
    leeway: int = 60,
    http: httpx.Client | None = None,
) -> dict[str, Any]:
    """Verify an id_token (RS256 via JWKS, ``iss``, ``aud``, ``exp``, ``nonce``); return its claims.

    Raises ``IdTokenError``.
    """
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding, rsa
    except ImportError as e:  # pragma: no cover
        raise ImportError('verify_id_token needs cryptography: pip install "restorehub[oauth]"') from e

    parts = id_token.split(".")
    if len(parts) != 3:
        raise IdTokenError("Not a JWT")
    try:
        header = json.loads(_unb64url(parts[0]))
        claims: dict[str, Any] = json.loads(_unb64url(parts[1]))
        sig = _unb64url(parts[2])
    except ValueError as e:
        raise IdTokenError("Malformed JWT") from e
    if header.get("alg") != "RS256":
        raise IdTokenError(f"Unsupported alg {header.get('alg')}")

    kid = header.get("kid")
    url = f"{issuer}/.well-known/jwks.json"

    def pick(keys: list[dict[str, Any]]) -> dict[str, Any] | None:
        return next((k for k in keys if k.get("kty") == "RSA" and (not kid or k.get("kid") == kid)), None)

    jwk = pick(jwks["keys"] if jwks else _keys(url, http, False))
    if jwk is None and jwks is None:
        jwk = pick(_keys(url, http, True))  # key rotated since we cached
    if jwk is None:
        raise IdTokenError(f"No JWKS key for kid {kid}")

    pub = rsa.RSAPublicNumbers(
        int.from_bytes(_unb64url(jwk["e"]), "big"), int.from_bytes(_unb64url(jwk["n"]), "big")
    ).public_key()
    try:
        pub.verify(sig, f"{parts[0]}.{parts[1]}".encode(), padding.PKCS1v15(), hashes.SHA256())
    except InvalidSignature as e:
        raise IdTokenError("Bad signature") from e

    now = time.time()
    exp = claims.get("exp")
    if not isinstance(exp, (int, float)) or exp + leeway < now:
        raise IdTokenError("Token expired")
    if claims.get("iss") != issuer:
        raise IdTokenError("Wrong issuer")
    aud = claims.get("aud")
    if client_id not in (aud if isinstance(aud, list) else [aud]):
        raise IdTokenError("Wrong audience")
    if nonce is not None and claims.get("nonce") != nonce:
        raise IdTokenError("Nonce mismatch")
    return claims
