from __future__ import annotations

from collections.abc import Mapping
from types import TracebackType

import httpx

from ._base import DEFAULT_MAX_RETRIES, DEFAULT_TIMEOUT, AsyncTransport, SyncTransport
from ._extras import AsyncMembers, AsyncWidget, Members, Widget
from ._generated import _AsyncNamespaces, _Namespaces


class RestoreHub(_Namespaces):
    """Synchronous Restore Hub client.

    >>> client = RestoreHub(api_key="rh_...")  # or set RESTOREHUB_API_KEY
    >>> for server in client.servers.iter_servers():
    ...     print(server["name"])
    """

    def __init__(
        self,
        api_key: str | None = None,
        *,
        base_url: str | None = None,
        timeout: float | httpx.Timeout = DEFAULT_TIMEOUT,
        max_retries: int = DEFAULT_MAX_RETRIES,
        default_headers: Mapping[str, str] | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._transport = SyncTransport(
            api_key, base_url, timeout, max_retries, default_headers, http_client=http_client
        )
        self._init_namespaces(self._transport)
        self.members: Members = Members(self._transport)
        self.widget: Widget = Widget(self._transport)

    def close(self) -> None:
        self._transport.close()

    def __enter__(self) -> RestoreHub:
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        self.close()


class AsyncRestoreHub(_AsyncNamespaces):
    """Asynchronous Restore Hub client (``async with AsyncRestoreHub() as client: ...``)."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        base_url: str | None = None,
        timeout: float | httpx.Timeout = DEFAULT_TIMEOUT,
        max_retries: int = DEFAULT_MAX_RETRIES,
        default_headers: Mapping[str, str] | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._transport = AsyncTransport(
            api_key, base_url, timeout, max_retries, default_headers, http_client=http_client
        )
        self._init_namespaces(self._transport)
        self.members: AsyncMembers = AsyncMembers(self._transport)
        self.widget: AsyncWidget = AsyncWidget(self._transport)

    async def aclose(self) -> None:
        await self._transport.aclose()

    async def __aenter__(self) -> AsyncRestoreHub:
        return self

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        await self.aclose()
