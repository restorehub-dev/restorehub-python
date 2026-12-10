"""Hand-written additions over the generated resources (survive codegen)."""

from __future__ import annotations

import warnings
from collections.abc import Mapping
from typing import Any

from . import models
from ._generated import AsyncMembersResource, AsyncWidgetResource, MembersResource, WidgetResource

_MEMBERSHIP = "/api/v1/members/membership"
_VERIFY_MSG = "The widget is deprecated: use Login with Restore Hub (restorehub.oauth.verify_id_token)."
_MEMBERSHIP_MSG = "widget.membership_widget is deprecated: use members.check_membership."


def _warn(msg: str) -> None:
    warnings.warn(msg, DeprecationWarning, stacklevel=3)


class Members(MembersResource):
    def check_membership(self, body: Mapping[str, Any]) -> Any:
        """Is this user (``discordUserId``/``token``) or are these (``discordUserIds``, max 100) in the guild?

        ``POST /api/v1/members/membership``. Required scope: ``members:read``.
        """
        return self._t.request("POST", _MEMBERSHIP, json=body)


class AsyncMembers(AsyncMembersResource):
    async def check_membership(self, body: Mapping[str, Any]) -> Any:
        """Async ``members.check_membership``."""
        return await self._t.request("POST", _MEMBERSHIP, json=body)


class Widget(WidgetResource):
    def verify_token_widget(self, body: Mapping[str, Any]) -> models.VerifyTokenWidgetResponse:
        """Deprecated: use ``restorehub.oauth.verify_id_token``."""
        _warn(_VERIFY_MSG)
        return super().verify_token_widget(body)

    def membership_widget(self, body: Mapping[str, Any]) -> Any:
        """Deprecated alias of ``members.check_membership``."""
        _warn(_MEMBERSHIP_MSG)
        return super().membership_widget(body)


class AsyncWidget(AsyncWidgetResource):
    async def verify_token_widget(self, body: Mapping[str, Any]) -> models.VerifyTokenWidgetResponse:
        """Deprecated: use ``restorehub.oauth.verify_id_token``."""
        _warn(_VERIFY_MSG)
        return await super().verify_token_widget(body)

    async def membership_widget(self, body: Mapping[str, Any]) -> Any:
        """Deprecated alias of ``members.check_membership``."""
        _warn(_MEMBERSHIP_MSG)
        return await super().membership_widget(body)
