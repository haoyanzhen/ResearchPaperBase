"""Explicitly composed business API; callers own the engine and its lifecycle."""

import json
import re
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.engine import Engine

from rpb.adapters.admin_accounts import AdminAccountStore
from rpb.adapters.auth import AccountStore
from rpb.adapters.configuration_tasks import ConfigurationTasks
from rpb.adapters.construction import ConstructionInitializer
from rpb.adapters.llm import LLMStore
from rpb.adapters.material_text import validate_material_upload
from rpb.adapters.project_commands import ProjectUnitOfWork
from rpb.adapters.published_assets import PublishedAssetStore
from rpb.adapters.runs import RunStore
from rpb.adapters.search_terms import TermStore
from rpb.adapters.security import SecurityStore
from rpb.adapters.smtp import SMTPStore
from rpb.adapters.sources import SourceStore
from rpb.api.account import router_for
from rpb.api.admin_accounts import router_for as admin_router
from rpb.api.llm import router_for as llm_router
from rpb.api.projects import router_for as projects_router
from rpb.api.published_papers import router_for as published_router
from rpb.api.runs import router_for as runs_router
from rpb.api.search_terms import router_for as terms_router
from rpb.api.security import router_for as security_router
from rpb.api.smtp import router_for as smtp_router
from rpb.api.sources import router_for as sources_router
from rpb.modules.account_config.application.admin import AdminService
from rpb.modules.account_config.application.llm import LLMService
from rpb.modules.account_config.application.ports import AccountError
from rpb.modules.account_config.application.service import AccountService
from rpb.modules.construction.application.terms import TermService
from rpb.modules.knowledge.application.published_assets import PublishedAssetService
from rpb.modules.project.application.service import ProjectService


def create_business_app(
    engine: Engine, origin: str, encryption_key: bytes | None = None
) -> FastAPI:
    parsed = urlsplit(origin)
    if (
        parsed.scheme not in {"http", "https"}
        or parsed.path
        or parsed.query
        or parsed.fragment
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or (parsed.scheme == "http" and parsed.hostname not in {"127.0.0.1", "localhost", "::1"})
    ):
        raise ValueError("Explicit same-origin HTTPS or loopback HTTP origin required")
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    account = AccountStore(engine)
    smtp = SMTPStore(account, encryption_key, origin)
    app.state.smtp_store = smtp
    app.include_router(smtp_router(smtp, origin))
    app.include_router(security_router(LLMService(SecurityStore(account), origin)))
    app.include_router(admin_router(AdminService(AdminAccountStore(account), origin)))
    app.include_router(
        llm_router(LLMService(LLMStore(account, encryption_key, system=True), origin), system=True)
    )
    app.include_router(
        sources_router(
            LLMService(SourceStore(account, encryption_key, system=True), origin), system=True
        )
    )
    terms = TermStore(account, encryption_key)
    app.state.term_store = terms
    run_store = RunStore(terms)
    app.include_router(published_router(PublishedAssetService(PublishedAssetStore(terms))))
    from rpb.adapters.research import ResearchStore
    from rpb.adapters.review import ReviewStore
    from rpb.api.research import router_for as research_router
    from rpb.api.review import router_for as review_router
    from rpb.modules.research.application.sessions import ResearchService

    review_store = ReviewStore(terms)
    app.state.review_store = review_store
    app.include_router(review_router(review_store, origin))
    research_store = ResearchStore(terms)
    app.state.research_store = research_store
    app.include_router(research_router(ResearchService(research_store, origin)))
    from rpb.api.knowledge_evidence import router_for as evidence_router

    app.include_router(evidence_router(ResearchService(research_store, origin)))
    app.state.run_store = run_store
    app.include_router(runs_router(TermService(run_store, origin)))
    app.include_router(terms_router(TermService(terms, origin), validate_material_upload))
    sources = SourceStore(account, encryption_key)
    app.include_router(sources_router(LLMService(sources, origin)))
    app.include_router(
        llm_router(
            LLMService(
                ConfigurationTasks(
                    LLMStore(account, encryption_key),
                    sources,
                    smtp,
                    terms,
                    run_store,
                    research_store,
                    review_store,
                ),
                origin,
            )
        )
    )
    app.include_router(router_for(AccountService(account, origin), parsed.scheme == "https"))
    app.include_router(
        projects_router(ProjectService(ProjectUnitOfWork(account, ConstructionInitializer)), origin)
    )

    def error(
        request: Request, code: str, status: int, details: dict[str, Any] | None = None
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status,
            headers={
                "Cache-Control": "no-store",
                **({"Retry-After": "5"} if status == 429 else {}),
            },
            content={
                "error": {
                    "code": code,
                    "category": {"CONFIG": "configuration", "LOCK": "lock_conflict"}.get(
                        code.split("_", 1)[0], code.split("_", 1)[0].lower()
                    ),
                    "message": "资源不可用"
                    if code == "PERMISSION_RESOURCE_UNAVAILABLE"
                    else (details or {}).get("message", "Request could not be completed")
                    if (details or {}).get("reason") == "same_title_different_text"
                    else "Request could not be completed",
                    "retryable": False,
                    "details": details,
                    "recovery": None,
                },
                "meta": {"request_id": getattr(request.state, "request_id", str(uuid4()))},
            },
        )

    @app.exception_handler(AccountError)
    async def account_error(request: Request, exc: AccountError) -> JSONResponse:
        return error(request, exc.code, exc.status, exc.details)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
        code = (
            "VALIDATION_UNKNOWN_FIELD"
            if any(e["type"] == "extra_forbidden" for e in exc.errors())
            else "VALIDATION_FIELD_INVALID"
        )
        return error(request, code, 422)

    @app.middleware("http")
    async def boundary(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request.state.request_id = str(uuid4())
        supplement_upload = request.method == "POST" and re.fullmatch(
            r"/api/v1/projects/[^/]+/construction-workspace/supplements/upload", request.url.path
        )
        if request.method in {"POST", "PUT", "PATCH", "DELETE"} and not supplement_upload:
            if (
                request.headers.get("content-type", "").split(";", 1)[0].strip()
                != "application/json"
            ):
                return error(request, "VALIDATION_UNSUPPORTED_FORMAT", 415)
            # Full five-field analysis (up to 620000 Unicode characters) must be saveable.
            analysis_patch = request.method == "PATCH" and re.fullmatch(
                r"/api/v1/projects/[^/]+/construction-runs/[^/]+/candidates/[^/]+", request.url.path
            )
            limit = 4 * 1024 * 1024 if analysis_patch else 65536
            if re.match(r"^/api/v1/projects/[^/]+/review-runs(?:/|$)", request.url.path):
                limit = 1024 * 1024
            chunks, length = [], 0
            async for chunk in request.stream():
                length += len(chunk)
                if length > limit:
                    return error(request, "VALIDATION_PAYLOAD_TOO_LARGE", 413)
                chunks.append(chunk)
            request._body = b"".join(chunks)
            if (
                request.url.path.startswith(
                    (
                        "/api/v1/projects/",
                        "/api/v1/me/llm-configs",
                        "/api/v1/me/data-source-configs",
                        "/api/v1/admin/users",
                        "/api/v1/admin/llm-configs",
                        "/api/v1/admin/data-source-configs",
                        "/api/v1/admin/smtp-config",
                        "/api/v1/admin/security-config",
                    )
                )
                and request._body.strip()
            ):

                def unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
                    result: dict[str, object] = {}
                    for key, value in pairs:
                        if key in result:
                            raise ValueError("Duplicate key")
                        result[key] = value
                    return result

                try:
                    decoded = json.loads(request._body, object_pairs_hook=unique)
                    json.dumps(decoded, ensure_ascii=False, allow_nan=False).encode("utf-8")
                except ValueError, UnicodeError, RecursionError:
                    return error(request, "VALIDATION_FIELD_INVALID", 422)
            if request.method == "DELETE" and request._body.strip():
                return error(request, "VALIDATION_BAD_REQUEST", 400)
        try:
            response = await call_next(request)
        except Exception:
            return error(request, "STORAGE_INTERNAL_FAILURE", 500)
        response.headers["Cache-Control"] = "no-store"
        return response

    return app
