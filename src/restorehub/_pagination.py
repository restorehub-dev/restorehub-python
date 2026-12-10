"""Auto-pagination for both list styles the API uses.

* cursor lists return ``{"items": [...], "nextCursor": "..."}``
* page lists return ``{"data": [...], "pagination": {"page", "totalPages", ...}}``
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from typing import Any


def _as_dict(page: Any) -> Any:
    dump = getattr(page, "model_dump", None)
    return dump(by_alias=True) if callable(dump) else page


def page_items(page: Any) -> list[Any]:
    items_attr = getattr(page, "items", None)
    if isinstance(items_attr, list):  # typed pydantic page: keep the typed items
        return items_attr
    if not isinstance(page, dict):
        return []
    items = page.get("items", page.get("data"))
    return items if isinstance(items, list) else []


def next_params(page: Any, params: dict[str, Any]) -> dict[str, Any] | None:
    """Return the query params for the next page, or None at the end."""
    page = _as_dict(page)
    if not isinstance(page, dict):
        return None
    cursor = page.get("nextCursor")
    if cursor:
        return {**params, "cursor": cursor}
    p = page.get("pagination")
    if isinstance(p, dict) and page_items(page):
        cur, total = int(p.get("page") or 1), int(p.get("totalPages") or 0)
        if cur < total:
            return {**params, "page": cur + 1}
    return None


def iterate(fetch: Callable[..., Any], params: dict[str, Any]) -> Iterator[Any]:
    cur: dict[str, Any] | None = params
    while cur is not None:
        page = fetch(**cur)
        yield from page_items(page)
        cur = next_params(page, cur)


async def aiterate(fetch: Callable[..., Awaitable[Any]], params: dict[str, Any]) -> AsyncIterator[Any]:
    cur: dict[str, Any] | None = params
    while cur is not None:
        page = await fetch(**cur)
        for item in page_items(page):
            yield item
        cur = next_params(page, cur)
