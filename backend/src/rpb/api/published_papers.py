"""List sealed knowledge assets through the authenticated Project boundary."""

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Request

from rpb.modules.account_config.application.ports import AccountError
from rpb.modules.knowledge.application.published_assets import (
    PublishedAssetKind,
    PublishedAssetService,
)


def router_for(service: PublishedAssetService) -> APIRouter:
    router = APIRouter(prefix="/api/v1/projects/{project_id}")

    def listing(
        request: Request,
        project_id: UUID,
        knowledge_version_id: UUID | None,
        page_size: int,
        cursor: str | None,
        asset_kind: PublishedAssetKind,
    ) -> Any:
        if set(request.query_params) - {"knowledge_version_id", "page_size", "cursor"}:
            raise AccountError("VALIDATION_BAD_REQUEST", 400)
        data, next_cursor = service.list(
            request.cookies.get("rpb_session", ""),
            request.headers.get("x-expected-actor"),
            project_id,
            asset_kind,
            knowledge_version_id,
            page_size,
            cursor,
        )
        return {
            "data": data,
            "meta": {
                "request_id": request.state.request_id,
                "next_cursor": next_cursor,
                "has_more": next_cursor is not None,
            },
        }

    @router.get("/papers")
    def papers(
        request: Request,
        project_id: UUID,
        knowledge_version_id: UUID | None = None,
        page_size: int = 20,
        cursor: str | None = None,
    ) -> Any:
        return listing(request, project_id, knowledge_version_id, page_size, cursor, "papers")

    @router.get("/materials")
    def materials(
        request: Request,
        project_id: UUID,
        knowledge_version_id: UUID | None = None,
        page_size: int = 20,
        cursor: str | None = None,
    ) -> Any:
        return listing(request, project_id, knowledge_version_id, page_size, cursor, "materials")

    return router
