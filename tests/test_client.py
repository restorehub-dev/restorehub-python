import inspect
import json
import re

import httpx
import pydantic
import pytest
import respx

import restorehub
from restorehub import AsyncRestoreHub, RestoreHub, _base, webhooks

BASE = "https://api.restorehub.net"


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    sleeps = []
    monkeypatch.setattr(_base.time, "sleep", sleeps.append)
    return sleeps


@pytest.fixture
def client():
    return RestoreHub(api_key="rh_test")


@respx.mock
def test_auth_query_and_body(client):
    route = respx.post(f"{BASE}/api/v1/servers/s%2F1/backups").mock(
        return_value=httpx.Response(201, json={"id": "b1"})
    )
    assert client.backups.create_backups("s/1", {"name": "n"}) == {"id": "b1"}
    req = route.calls.last.request
    assert req.headers["authorization"] == "Bearer rh_test"
    assert json.loads(req.content) == {"name": "n"}

    q = respx.get(f"{BASE}/api/v1/servers/s1/discord-roles").mock(return_value=httpx.Response(200, json={}))
    client.discord_glue.get_discord_roles("s1", refresh=True)
    assert q.calls.last.request.url.params["refresh"] == "true"


@respx.mock
def test_plan_error(client):
    respx.post(f"{BASE}/api/v1/servers/s1/pull").mock(
        return_value=httpx.Response(
            403,
            json={
                "error": "Upgrade",
                "code": "FEATURE_NOT_AVAILABLE",
                "plan": "free",
                "planSource": "account",
                "requiredPlan": "premium",
                "upgradeUrl": "https://restorehub.net/pricing",
                "limit": {"name": "pulls", "value": 0},
            },
        )
    )
    with pytest.raises(restorehub.PlanError) as ei:
        client.members.create_pull("s1", {})
    e = ei.value
    assert (e.status, e.code, e.plan, e.required_plan) == (403, "FEATURE_NOT_AVAILABLE", "free", "premium")
    assert e.limit == {"name": "pulls", "value": 0}
    assert isinstance(e, restorehub.PermissionDeniedError)


@respx.mock
def test_scope_error_and_404(client):
    respx.get(f"{BASE}/api/v1/bots").mock(
        return_value=httpx.Response(
            403, json={"error": "nope", "requiredScope": "bots:read", "yourScopes": ["servers:read"]}
        )
    )
    with pytest.raises(restorehub.PermissionDeniedError) as ei:
        client.bots.list_bots()
    assert not isinstance(ei.value, restorehub.PlanError)
    assert ei.value.required_scope == "bots:read"
    respx.get(f"{BASE}/api/v1/bots/x").mock(return_value=httpx.Response(404, json={"error": "nf"}))
    with pytest.raises(restorehub.NotFoundError):
        client.bots.get_bots("x")


@respx.mock
def test_retry_after_on_429(client, no_sleep):
    route = respx.post(f"{BASE}/api/v1/servers/s1/pull").mock(
        side_effect=[
            httpx.Response(429, json={"error": "slow", "code": "RATE_LIMITED", "retryAfter": 7}),
            httpx.Response(200, json={"ok": True}),
        ]
    )
    assert client.members.create_pull("s1", {}) == {"ok": True}
    assert route.call_count == 2 and no_sleep == [7.0]


@respx.mock
def test_rate_limit_exhausted_uses_header(no_sleep):
    c = RestoreHub(api_key="rh", max_retries=1)
    respx.get(f"{BASE}/api/v1/overview").mock(
        return_value=httpx.Response(429, headers={"Retry-After": "3"}, json={"error": "slow"})
    )
    with pytest.raises(restorehub.RateLimitError) as ei:
        c.analytics.get_overview()
    assert ei.value.retry_after == 3.0 and no_sleep == [3.0]


@respx.mock
def test_no_retry_for_writes_on_5xx(client):
    route = respx.post(f"{BASE}/api/v1/servers").mock(return_value=httpx.Response(502, json={"error": "x"}))
    with pytest.raises(restorehub.InternalServerError):
        client.servers.create_servers({"name": "a"})
    assert route.call_count == 1
    get = respx.get(f"{BASE}/api/v1/servers").mock(return_value=httpx.Response(503))
    with pytest.raises(restorehub.InternalServerError):
        client.servers.list_servers()
    assert get.call_count == 3


@respx.mock
def test_page_pagination(client):
    def handler(request):
        page = int(request.url.params.get("page", 1))
        return httpx.Response(
            200, json={"data": [{"n": page}], "pagination": {"page": page, "limit": 1, "totalPages": 3}}
        )

    respx.get(f"{BASE}/api/v1/servers").mock(side_effect=handler)
    assert [s["n"] for s in client.servers.iter_servers(limit=1)] == [1, 2, 3]


@respx.mock
async def test_async_cursor_pagination_typed():
    def pull(i):
        return {
            "id": i,
            "discordUserId": "1",
            "source": "widget",
            "targetGuildId": "g",
            "result": "joined",
            "reason": None,
            "createdAt": "2026-01-01T00:00:00Z",
        }

    pages = {
        None: {"items": [pull("a")], "nextCursor": "c2"},
        "c2": {"items": [pull("b")], "nextCursor": None},
    }
    respx.get(f"{BASE}/api/v1/servers/s1/pulls").mock(
        side_effect=lambda r: httpx.Response(200, json=pages[r.url.params.get("cursor")])
    )
    async with AsyncRestoreHub(api_key="rh") as c:
        ids = [p.id async for p in c.members.iter_pulls("s1")]
    assert ids == ["a", "b"]


@respx.mock
def test_multipart_upload(client):
    route = respx.post(f"{BASE}/api/v1/upload").mock(return_value=httpx.Response(200, json={"url": "u"}))
    client.upload.create_upload(("a.png", b"\x89PNG", "image/png"), folder="ads")
    body = route.calls.last.request.content
    assert b'name="file"' in body and b'name="folder"' in body


def _path_regex(path):
    return (
        "^"
        + BASE
        + re.sub(r"\{[^}]+\}", "[^/]+", re.escape(path).replace(r"\{", "{").replace(r"\}", "}"))
        + "$"
    )


@respx.mock
def test_every_operation_hits_its_route(client):
    spec = json.load(open("spec/openapi.json"))
    expected = {
        (m.upper(), p)
        for p, item in spec["paths"].items()
        for m in item
        if m in ("get", "post", "put", "patch", "delete")
    }
    seen = set()
    for method, path in expected:
        respx.route(method=method, url__regex=_path_regex(path)).mock(
            return_value=httpx.Response(200, json={})
        )
    count = 0
    for ns_name, ns in vars(client).items():
        if ns_name.startswith("_"):
            continue
        for name, fn in inspect.getmembers(ns, inspect.ismethod):
            if name.startswith("_") or name.startswith("iter_") or name == "check_membership":  # hand-written, not in spec yet
                continue
            sig = inspect.signature(fn)
            args = [
                ("file.png", b"x") if p.name == "file" else ({} if p.name == "body" else "x")
                for p in sig.parameters.values()
                if p.default is inspect.Parameter.empty and p.kind is p.POSITIONAL_OR_KEYWORD
            ]
            try:
                fn(*args)
            except pydantic.ValidationError:
                pass  # typed response with required fields; the request still went out
            req = respx.calls.last.request
            seen.add(req.method)
            count += 1
    assert count == restorehub.OPERATION_COUNT == len(expected) == 182
    assert seen == {"GET", "POST", "PUT", "PATCH", "DELETE"}


def test_webhook_verify():
    body = b'{"id":"evt_1","type":"member.verified","data":{}}'
    header = webhooks.sign(body, "whsec_x")
    assert webhooks.construct_event(body, header, "whsec_x")["type"] == "member.verified"
    with pytest.raises(webhooks.WebhookVerificationError):
        webhooks.verify(body + b" ", header, "whsec_x")
    with pytest.raises(webhooks.WebhookVerificationError):
        webhooks.verify(body, header, "other")
    with pytest.raises(webhooks.WebhookVerificationError):
        webhooks.verify(body, webhooks.sign(body, "whsec_x", timestamp=1), "whsec_x")
    with pytest.raises(webhooks.WebhookVerificationError):
        webhooks.verify(body, None, "whsec_x")
    with pytest.raises(webhooks.WebhookVerificationError):
        webhooks.verify(body, "t=abc,v1=00", "whsec_x")


def test_webhook_known_vector():
    # HMAC-SHA256("secret", "1700000000.{}") computed independently.
    import hashlib
    import hmac

    mac = hmac.new(b"secret", b"1700000000.{}", hashlib.sha256).hexdigest()
    webhooks.verify(b"{}", f"t=1700000000,v1={mac}", "secret", now=1700000000)


def test_env_api_key(monkeypatch):
    monkeypatch.setenv("RESTOREHUB_API_KEY", "rh_env")
    assert RestoreHub()._transport._headers["Authorization"] == "Bearer rh_env"


def test_examples_import():
    import importlib.util

    for name in ("fastapi_webhook", "flask_webhook"):
        spec = importlib.util.spec_from_file_location(name, f"examples/{name}.py")
        assert spec and spec.loader
        spec.loader.exec_module(importlib.util.module_from_spec(spec))
