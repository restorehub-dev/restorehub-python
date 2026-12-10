import base64
import hashlib
import json
import time
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import respx
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from restorehub import oauth

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_n = KEY.public_key().public_numbers()


def _b(i: int) -> str:
    return base64.urlsafe_b64encode(i.to_bytes((i.bit_length() + 7) // 8, "big")).rstrip(b"=").decode()


JWKS = {"keys": [{"kty": "RSA", "kid": "k1", "alg": "RS256", "n": _b(_n.n), "e": _b(_n.e)}]}


def _enc(o) -> str:
    return base64.urlsafe_b64encode(json.dumps(o).encode()).rstrip(b"=").decode()


def id_token(**over):
    now = int(time.time())
    h = _enc({"alg": "RS256", "kid": "k1"})
    p = _enc(
        {
            "sub": "42",
            "iss": oauth.ISSUER,
            "aud": "rhc_1",
            "iat": now,
            "exp": now + 600,
            "nonce": "n1",
            **over,
        }
    )
    sig = KEY.sign(f"{h}.{p}".encode(), padding.PKCS1v15(), hashes.SHA256())
    return f"{h}.{p}.{base64.urlsafe_b64encode(sig).rstrip(b'=').decode()}"


def test_authorization_url_pkce():
    r = oauth.create_authorization_url(
        client_id="rhc_1", redirect_uri="https://app.test/cb", scope=["openid", "guilds"], prompt="login"
    )
    u = urlparse(r["url"])
    q = {k: v[0] for k, v in parse_qs(u.query).items()}
    assert f"{u.scheme}://{u.netloc}{u.path}" == f"{oauth.ISSUER}/authorize"
    assert (
        q["scope"] == "openid guilds"
        and q["state"] == r["state"]
        and q["nonce"] == r["nonce"]
        and q["prompt"] == "login"
    )
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(r["code_verifier"].encode()).digest()).rstrip(b"=").decode()
    )
    assert q["code_challenge"] == challenge and q["code_challenge_method"] == "S256"


@respx.mock
def test_exchange_and_refresh():
    route = respx.post(f"{oauth.ISSUER}/token").mock(
        return_value=httpx.Response(200, json={"access_token": "rha_x", "id_token": "t"})
    )
    assert (
        oauth.exchange_code(
            client_id="rhc_1", client_secret="sec", code="c", redirect_uri="r", code_verifier="v"
        )["access_token"]
        == "rha_x"
    )
    form = {k: v[0] for k, v in parse_qs(route.calls[0].request.content.decode()).items()}
    assert form == {
        "grant_type": "authorization_code",
        "code": "c",
        "redirect_uri": "r",
        "code_verifier": "v",
        "client_id": "rhc_1",
        "client_secret": "sec",
    }
    oauth.refresh_token(client_id="rhc_1", refresh_token="rhr_y")
    form = {k: v[0] for k, v in parse_qs(route.calls[1].request.content.decode()).items()}
    assert form == {"grant_type": "refresh_token", "refresh_token": "rhr_y", "client_id": "rhc_1"}


@respx.mock
def test_token_error():
    respx.post(f"{oauth.ISSUER}/token").mock(
        return_value=httpx.Response(400, json={"error": "invalid_grant", "error_description": "code expired"})
    )
    with pytest.raises(oauth.OAuthError) as e:
        oauth.exchange_code(client_id="c", code="x", redirect_uri="r", code_verifier="v")
    assert e.value.error == "invalid_grant" and e.value.status == 400


def test_verify_id_token():
    assert oauth.verify_id_token(id_token(), client_id="rhc_1", nonce="n1", jwks=JWKS)["sub"] == "42"
    for tok, kw, msg in [
        (id_token(aud="rhc_2"), {}, "audience"),
        (id_token(iss="restorehub.net"), {}, "issuer"),
        (id_token(), {"nonce": "other"}, "Nonce"),
        (id_token(exp=1), {}, "expired"),
    ]:
        with pytest.raises(oauth.IdTokenError, match=msg):
            oauth.verify_id_token(tok, client_id="rhc_1", jwks=JWKS, **kw)
    h, _, s = id_token().split(".")
    with pytest.raises(oauth.IdTokenError, match="signature"):
        oauth.verify_id_token(f"{h}.{_enc({'sub': 'evil'})}.{s}", client_id="rhc_1", jwks=JWKS)


@respx.mock
def test_verify_fetches_jwks_and_userinfo():
    respx.get(oauth.JWKS_URL).mock(return_value=httpx.Response(200, json=JWKS))
    assert oauth.verify_id_token(id_token(), client_id="rhc_1")["sub"] == "42"
    ui = respx.get(f"{oauth.ISSUER}/userinfo").mock(
        return_value=httpx.Response(200, json={"sub": "42", "guilds": []})
    )
    assert oauth.userinfo("rha_x")["sub"] == "42"
    assert ui.calls[0].request.headers["authorization"] == "Bearer rha_x"


@respx.mock
def test_members_check_membership_and_widget_deprecations():
    from restorehub import RestoreHub

    route = respx.post("https://api.restorehub.net/api/v1/members/membership").mock(return_value=httpx.Response(200, json={"inGuild": True}))
    old = respx.post("https://api.restorehub.net/api/v1/widget/membership").mock(return_value=httpx.Response(200, json={"inGuild": True}))
    rh = RestoreHub(api_key="rh_test")
    assert rh.members.check_membership({"discordUserId": "1", "guildId": "2"}) == {"inGuild": True}
    assert route.called
    with pytest.warns(DeprecationWarning, match="members.check_membership"):
        rh.widget.membership_widget({"discordUserId": "1"})
    assert old.called
