# Restore Hub Python SDK

[![CI](https://github.com/restorehub-dev/restorehub-python/actions/workflows/ci.yml/badge.svg)](https://github.com/restorehub-dev/restorehub-python/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/restorehub.svg)](https://pypi.org/project/restorehub/)
[![Python](https://img.shields.io/pypi/pyversions/restorehub.svg)](https://pypi.org/project/restorehub/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Official Python client for the [Restore Hub](https://restorehub.net) API: Discord
verification, server backups and member restore. Sync and async clients, typed errors,
automatic retries, auto-pagination and webhook verification. Every one of the 182
operations in the public OpenAPI spec is available.

## Install

```bash
pip install restorehub
```

Requires Python 3.10+.

## Quickstart

```python
from restorehub import RestoreHub

client = RestoreHub(api_key="rh_...")  # or set RESTOREHUB_API_KEY

me = client.api_keys.get_api_keys_me()
for server in client.servers.iter_servers():  # follows every page for you
    print(server["id"], server["name"])

backup = client.backups.create_backups("server_id", {"name": "nightly"})
```

Async:

```python
import asyncio
from restorehub import AsyncRestoreHub

async def main() -> None:
    async with AsyncRestoreHub() as client:
        async for pull in client.members.iter_pulls("server_id"):
            print(pull.discord_user_id, pull.status)

asyncio.run(main())
```

### Resources

Methods are grouped by the spec's tags: `client.servers`, `client.members`,
`client.backups`, `client.templates`, `client.widget`, `client.server_config`,
`client.bots`, `client.blacklist`, `client.billing`, `client.marketplace`, `client.ads`,
`client.api_keys`, `client.audit_log`, and more. Path parameters are positional
(`server_id`, `member_id`, ...), request bodies are passed as a dict, query parameters
are keyword-only. Endpoints whose response is described in the spec return pydantic v2
models from `restorehub.models`; the rest return parsed JSON.

### Errors

```python
from restorehub import PlanError, RateLimitError, NotFoundError, RestoreHubError

try:
    client.members.create_pull("server_id", {"targetGuildId": "123"})
except PlanError as e:
    print(e.code, e.plan, e.required_plan, e.upgrade_url, e.limit)
except RateLimitError as e:
    print("retry in", e.retry_after)
except NotFoundError:
    ...
except RestoreHubError as e:
    print(e.status, e.code, e.message, e.body)
```

| Status | Exception |
|---|---|
| 400 | `BadRequestError` |
| 401 | `AuthenticationError` |
| 403 | `PermissionDeniedError` (missing scope: `required_scope`, `your_scopes`) or `PlanError` |
| 404 | `NotFoundError` |
| 409 | `ConflictError` |
| 429 | `RateLimitError` |
| 5xx | `InternalServerError` |
| network | `APIConnectionError` / `APITimeoutError` |

### Retries

`max_retries` (default 2) retries 429 responses on every method, sleeping for
`Retry-After` (or the envelope's `retryAfter`). 5xx and connection errors are retried for
GET only, because most writes are not idempotent.

### Webhooks

```python
from restorehub import webhooks

event = webhooks.construct_event(raw_body, request.headers["X-RestoreHub-Signature"], secret)
```

Pass the raw request body. Signatures older than 5 minutes are rejected (`tolerance=`).
See `examples/fastapi_webhook.py` and `examples/flask_webhook.py`.

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
python scripts/generate.py   # regenerate from spec/openapi.json
ruff check . && mypy && pytest
```

`src/restorehub/_generated.py` and `models.py` are generated; edit the generator instead.

## License

MIT
