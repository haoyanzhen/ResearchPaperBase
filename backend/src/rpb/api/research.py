"""Authenticated session creation and recovery; reading never starts generation."""

from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from rpb.modules.account_config.application.ports import AccountError
from rpb.modules.research.application.sessions import ResearchService


class ResearchCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Annotated[str, Field(min_length=1, max_length=200)] = "新研究会话"

    @field_validator("title")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Blank title")
        return value


class ModelSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: Literal["user", "system"]
    config_id: UUID
    model_id: Annotated[str, Field(min_length=1, max_length=200, pattern=r"\S")]


class ResearchMessageSend(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: str | None = None
    text: Annotated[str, Field(min_length=1, max_length=200000)]
    model_selection: ModelSelection
    # "guided" is accepted on the wire solely to replay a matching legacy receipt.
    agent_constraint: Literal["free", "guided", "strict"] = "free"

    @field_validator("text")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Blank message")
        return value


class RevisionCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: str | None = None


class ContinueWithoutEvidence(RevisionCommand):
    confirmation_token: Annotated[str, Field(min_length=1, max_length=256)]
    acknowledged_risk_ids: list[str]


def router_for(service: ResearchService) -> APIRouter:
    router = APIRouter(prefix="/api/v1/projects/{project_id}/research-sessions")

    def call(request: Request, project_id: UUID, operation: str, data: Any) -> Any:
        result = service.call(
            operation,
            request.cookies.get("rpb_session", ""),
            request.headers.get("origin"),
            request.headers.get("x-csrf-token"),
            str(project_id),
            data,
            request.headers.get("idempotency-key"),
            operation in {"create", "send_message", "cancel_response", "continue_without_evidence"},
            request.headers.get("x-expected-actor"),
        )
        meta: dict[str, Any] = {"request_id": request.state.request_id}
        if operation in {"create", "send_message", "cancel_response", "continue_without_evidence"}:
            meta["idempotency_expires_at"] = result["expires_at"]
            if result["original_request_id"] != request.state.request_id:
                meta["original_request_id"] = result["original_request_id"]
            result = result["value"]
        if operation in {"list", "turns"}:
            cursor = result.pop("next_cursor")
            meta.update(next_cursor=cursor, has_more=cursor is not None)
        return {"data": result, "meta": meta}

    @router.post("", status_code=201)
    def create(request: Request, response: Response, project_id: UUID, body: ResearchCreate) -> Any:
        result = call(
            request,
            project_id,
            "create",
            {"body": body.model_dump(), "request_id": request.state.request_id},
        )
        response.headers["Location"] = (
            f"/api/v1/projects/{project_id}/research-sessions/{result['data']['id']}"
        )
        return result

    @router.get("")
    def listing(
        request: Request,
        project_id: UUID,
        page_size: Annotated[int, Query(ge=1, le=100)] = 20,
        cursor: Annotated[str | None, Query(max_length=4096)] = None,
    ) -> Any:
        if set(request.query_params) - {"page_size", "cursor"}:
            raise AccountError("VALIDATION_BAD_REQUEST", 400)
        return call(request, project_id, "list", {"page_size": page_size, "cursor": cursor})

    @router.get("/{session_id}")
    def read(request: Request, project_id: UUID, session_id: UUID) -> Any:
        if request.query_params:
            raise AccountError("VALIDATION_BAD_REQUEST", 400)
        return call(request, project_id, "read", {"session_id": str(session_id)})

    @router.get("/{session_id}/turns")
    def turns(
        request: Request,
        project_id: UUID,
        session_id: UUID,
        page_size: Annotated[int, Query(ge=1, le=100)] = 20,
        cursor: Annotated[str | None, Query(max_length=4096)] = None,
    ) -> Any:
        if set(request.query_params) - {"page_size", "cursor"}:
            raise AccountError("VALIDATION_BAD_REQUEST", 400)
        return call(
            request,
            project_id,
            "turns",
            {"session_id": str(session_id), "page_size": page_size, "cursor": cursor},
        )

    @router.post("/{session_id}/messages", status_code=202)
    def send(
        request: Request,
        response: Response,
        project_id: UUID,
        session_id: UUID,
        body: ResearchMessageSend,
    ) -> Any:
        result = call(
            request,
            project_id,
            "send_message",
            {
                "session_id": str(session_id),
                "body": body.model_dump(
                    mode="json",
                    exclude_unset=True,
                ),
                "request_id": request.state.request_id,
            },
        )
        response.headers["Location"] = result["data"]["task"]["status_url"]
        return result

    @router.get("/{session_id}/attempts/{attempt_id}")
    def attempt(request: Request, project_id: UUID, session_id: UUID, attempt_id: UUID) -> Any:
        if request.query_params:
            raise AccountError("VALIDATION_BAD_REQUEST", 400)
        return call(
            request,
            project_id,
            "attempt",
            {"session_id": str(session_id), "attempt_id": str(attempt_id)},
        )

    @router.post("/{session_id}/attempts/{attempt_id}/cancel")
    def cancel(
        request: Request,
        project_id: UUID,
        session_id: UUID,
        attempt_id: UUID,
        body: RevisionCommand,
    ) -> Any:
        return call(
            request,
            project_id,
            "cancel_response",
            {
                "session_id": str(session_id),
                "attempt_id": str(attempt_id),
                "body": body.model_dump(),
                "request_id": request.state.request_id,
            },
        )

    @router.post("/{session_id}/attempts/{attempt_id}/continue-without-evidence", status_code=202)
    def continue_without_evidence(
        request: Request,
        response: Response,
        project_id: UUID,
        session_id: UUID,
        attempt_id: UUID,
        body: ContinueWithoutEvidence,
    ) -> Any:
        result = call(
            request,
            project_id,
            "continue_without_evidence",
            {
                "session_id": str(session_id),
                "attempt_id": str(attempt_id),
                "body": body.model_dump(),
                "request_id": request.state.request_id,
            },
        )
        response.headers["Location"] = result["data"]["status_url"]
        return result

    return router
