"""Authorize and bind published asset listings to a single knowledge version."""

import base64
import binascii
import json
from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import Any, Literal, Protocol
from uuid import UUID

from rpb.modules.account_config.application.ports import AccountError

PublishedAssetKind = Literal["papers", "materials"]


class PublishedAssetRead(Protocol):
    @property
    def actor_id(self) -> UUID: ...

    def require_project(self, project_id: UUID) -> None: ...

    def default_version(self, project_id: UUID) -> UUID | None: ...

    def list_page(
        self,
        project_id: UUID,
        version: UUID,
        asset_kind: PublishedAssetKind,
        page_size: int,
        cursor: str | None,
    ) -> tuple[list[dict[str, Any]], str | None]: ...


class PublishedAssetService:
    def __init__(
        self, open_read: Callable[[str], AbstractContextManager[PublishedAssetRead]]
    ) -> None:
        self.open_read = open_read

    def list(
        self,
        token: str,
        expected_actor: str | None,
        project_id: UUID,
        asset_kind: PublishedAssetKind,
        version: UUID | None,
        page_size: int,
        cursor: str | None,
    ) -> tuple[dict[str, Any], str | None]:
        with self.open_read(token) as read:
            if expected_actor and expected_actor != str(read.actor_id):
                raise AccountError("AUTH_SESSION_INVALID", 401)
            read.require_project(project_id)
            if cursor and version is None:
                # Use the claim to select the snapshot. The page reader verifies its signature
                # and scope against that snapshot before returning any assets.
                try:
                    if len(cursor) > 4096:
                        raise ValueError("cursor length")
                    claim = json.loads(base64.urlsafe_b64decode(cursor.split(".")[0]))
                    version = UUID(claim["scope"][2])
                except ValueError, KeyError, TypeError, IndexError, binascii.Error, AttributeError:
                    raise AccountError("VALIDATION_CURSOR_MISMATCH", 400) from None
            version = version or read.default_version(project_id)
            if not version:
                raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
            items, next_cursor = read.list_page(project_id, version, asset_kind, page_size, cursor)
            return {"items": items, "knowledge_version_id": str(version)}, next_cursor
