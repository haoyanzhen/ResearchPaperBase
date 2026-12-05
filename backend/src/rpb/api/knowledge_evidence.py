"""Authorized historical reference and asset reads, never implicit latest repair."""

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response

from rpb.modules.account_config.application.ports import AccountError
from rpb.modules.research.application.sessions import ResearchService


def router_for(service: ResearchService) -> APIRouter:
    router = APIRouter(prefix="/api/v1/projects/{project_id}")

    def call(request: Request, project_id: UUID, operation: str, data: Any) -> Any:
        allowed = {"knowledge_version_id"}
        if operation == "published_file_access":
            allowed.add("document_asset_id")
        if operation == "read_published_graph":
            allowed.update({"focus_node_id", "cursor", "page_size"})
        if set(request.query_params) - allowed:
            raise AccountError("VALIDATION_BAD_REQUEST", 400)
        value = service.call(
            operation,
            request.cookies.get("rpb_session", ""),
            request.headers.get("origin"),
            None,
            str(project_id),
            data,
            None,
            False,
            request.headers.get("x-expected-actor"),
        )
        meta = {"request_id": request.state.request_id}
        if operation == "read_published_graph":
            cursor = value.pop("next_cursor")
            meta.update(
                next_cursor=cursor, has_more=cursor is not None, page_size=data["page_size"]
            )
        return {"data": value, "meta": meta}

    @router.get("/evidence/{evidence_id}")
    def evidence(
        request: Request, project_id: UUID, evidence_id: UUID, knowledge_version_id: UUID
    ) -> Any:
        return call(
            request,
            project_id,
            "resolve_evidence",
            {"evidence_id": evidence_id, "version_id": knowledge_version_id},
        )

    @router.get("/papers/{asset_id}")
    def paper(
        request: Request, project_id: UUID, asset_id: UUID, knowledge_version_id: UUID | None = None
    ) -> Any:
        return call(
            request,
            project_id,
            "read_published_paper",
            {"asset_id": asset_id, "version_id": knowledge_version_id},
        )

    @router.get("/materials/{asset_id}")
    def material_detail(
        request: Request, project_id: UUID, asset_id: UUID, knowledge_version_id: UUID | None = None
    ) -> Any:
        return call(
            request,
            project_id,
            "read_published_material",
            {"asset_id": asset_id, "version_id": knowledge_version_id},
        )

    @router.get("/graph")
    def graph(
        request: Request,
        project_id: UUID,
        knowledge_version_id: UUID | None = None,
        focus_node_id: UUID | None = None,
        cursor: str | None = None,
        page_size: int = Query(20, ge=1, le=100),
    ) -> Any:
        return call(
            request,
            project_id,
            "read_published_graph",
            {
                "version_id": knowledge_version_id,
                "focus_node_id": focus_node_id,
                "cursor": cursor,
                "page_size": page_size,
            },
        )

    @router.get("/materials/{asset_id}/file-access")
    def material_file_access(
        request: Request,
        project_id: UUID,
        asset_id: UUID,
        knowledge_version_id: UUID,
        document_asset_id: UUID,
    ) -> Any:
        return call(
            request,
            project_id,
            "published_file_access",
            {
                "version_id": knowledge_version_id,
                "asset_id": asset_id,
                "document_id": document_asset_id,
                "asset_kind": "material",
            },
        )

    @router.get("/papers/{asset_id}/file-access")
    def file_access(
        request: Request,
        project_id: UUID,
        asset_id: UUID,
        knowledge_version_id: UUID,
        document_asset_id: UUID,
    ) -> Any:
        return call(
            request,
            project_id,
            "published_file_access",
            {
                "version_id": knowledge_version_id,
                "asset_id": asset_id,
                "document_id": document_asset_id,
                "asset_kind": "paper",
            },
        )

    @router.get("/files/{asset_id}/download")
    def download(
        request: Request, project_id: UUID, asset_id: UUID, knowledge_version_id: UUID
    ) -> Response:
        meta, content = call(
            request,
            project_id,
            "published_file_download",
            {"version_id": knowledge_version_id, "document_id": asset_id},
        )["data"]
        return Response(
            content,
            media_type=meta["media_type"],
            headers={
                "Content-Disposition": 'attachment; filename="' + meta["filename"] + '"',
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "no-store",
            },
        )

    return router
