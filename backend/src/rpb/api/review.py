"""HTTP contracts for Review admission, outline confirmation and chapter editing."""

from typing import Annotated, Any, Literal, Self
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from rpb.api.research import ModelSelection
from rpb.modules.account_config.application.ports import AccountError


def database_text(value: str) -> str:
    if "\x00" in value:
        raise ValueError("Unsupported text character")
    return value


Text = Annotated[
    str, Field(min_length=1, max_length=200000, pattern=r"\S"), AfterValidator(database_text)
]
Description = Annotated[str, Field(max_length=10000), AfterValidator(database_text)]


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Create(Command):
    topic: Text
    scope: Description = ""
    requirements: Description = ""
    model_selection: ModelSelection


class Revision(Command):
    expected_revision: Annotated[str, Field(min_length=1, max_length=128)] | None = None


class Confirm(Revision):
    confirmation_token: Annotated[str, Field(min_length=1, max_length=512)]
    acknowledged_risk_ids: list[str]


class Generate(Revision):
    model_selection: ModelSelection
    acknowledged_risk_ids: list[str]
    confirmation_token: Annotated[str, Field(min_length=1, max_length=512)] | None = None


class BriefChanges(Command):
    topic: Text | None = None
    scope: Description | None = None
    requirements: Description | None = None

    @model_validator(mode="after")
    def supplied_changes(self):
        fields = self.model_fields_set & {"topic", "scope", "requirements"}
        if not fields or any(getattr(self, key) is None for key in fields):
            raise ValueError("Provide at least one non-null brief field")
        return self


class BriefEdit(BriefChanges, Revision):
    confirmation_token: Annotated[str, Field(min_length=1, max_length=512)] | None = None
    acknowledged_risk_ids: list[str]


class BriefPreview(Revision):
    action: Literal["edit"]
    proposed_changes: BriefChanges


class OutlineEntry(Command):
    id: UUID | None = None
    title: Text
    type: Annotated[
        str, Field(min_length=1, max_length=64, pattern=r"\S"), AfterValidator(database_text)
    ]
    order: Annotated[int, Field(strict=True, ge=0)]
    required: Annotated[bool, Field(strict=True)]
    key_points: list[Text]


class OutlineChanges(Command):
    title: Text | None = None
    abstract_prompt: Text | None = None
    chapters: Annotated[list[OutlineEntry], Field(min_length=1)] | None = None

    @model_validator(mode="after")
    def validate_changes(self) -> Self:
        fields = self.model_fields_set & {"title", "abstract_prompt", "chapters"}
        if not fields or any(getattr(self, field) is None for field in fields):
            raise ValueError("Provide at least one non-null outline field")
        if self.chapters:
            ids = [entry.id for entry in self.chapters if entry.id]
            orders = sorted(entry.order for entry in self.chapters)
            if len(ids) != len(set(ids)) or orders != list(range(len(orders))):
                raise ValueError("Invalid chapter identity or order")
        return self


class OutlineEdit(OutlineChanges, Revision):
    acknowledged_risk_ids: list[str]
    confirmation_token: Annotated[str, Field(min_length=1, max_length=512)] | None = None


class OutlineEditPreview(Revision):
    action: Literal["edit"]
    proposed_changes: OutlineChanges


class FinalChapterSource(Command):
    chapter_id: UUID
    revision: UUID


class FinalSources(Command):
    outline_revision: UUID
    chapters: list[FinalChapterSource]


class Finalize(Generate):
    source_revisions: FinalSources


class Complete(Revision):
    final_id: UUID
    final_revision: Annotated[str, Field(min_length=1, max_length=128)]


class Edit(Revision):
    markdown: Text


class IssueResolution(Revision):
    issue_revision: Annotated[str, Field(min_length=1, max_length=128)]


class ApplyIssue(IssueResolution):
    action: Literal["apply"]
    replacement_markdown: Text


class IgnoreIssue(IssueResolution):
    action: Literal["ignore"]


class FinalIssueResolution(IssueResolution):
    action: Literal["handled", "ignore"]
    note: Description | None = None


class ConfirmPreview(Revision):
    action: Literal["confirm"]


class GenerateParameters(Command):
    model_selection: ModelSelection


class ChapterGeneratePreview(Revision):
    action: Literal["generate"]
    proposed_changes: GenerateParameters


class ComponentSelection(Command):
    components: Annotated[
        list[Literal["abstract", "references"]], Field(min_length=1, max_length=2)
    ]

    @model_validator(mode="after")
    def unique_selection(self):
        if len(set(self.components)) != len(self.components):
            raise ValueError("Duplicate final component")
        return self


class ComponentParameters(ComponentSelection, GenerateParameters):
    pass


class GenerateComponents(ComponentSelection, Generate):
    pass


class RejectPreview(Revision):
    action: Literal["reject"]


class ComponentPreview(Revision):
    action: Literal["generate_components"]
    proposed_changes: ComponentParameters


class Cancel(Revision):
    attempt_id: UUID


def router_for(store, origin):
    router = APIRouter(prefix="/api/v1/projects/{project_id}/review-runs")

    def call(
        request: Request,
        pid: UUID,
        operation: str,
        *,
        rid: UUID | None = None,
        cid: UUID | None = None,
        tid: UUID | None = None,
        iid: UUID | None = None,
        fid: UUID | None = None,
        body: BaseModel | None = None,
        query: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        cookie = request.cookies.get("rpb_session", "")
        if not cookie:
            raise AccountError("AUTH_REQUIRED", 401)
        csrf = None
        if request.method != "GET":
            csrf = request.headers.get("x-csrf-token")
            if not csrf or request.headers.get("origin") != origin:
                raise AccountError("PERMISSION_CSRF_REJECTED", 403)
        if set(request.query_params) - set(query or {}):
            raise AccountError("VALIDATION_BAD_REQUEST", 400)
        data = dict(query or {}, request_id=request.state.request_id)
        for k, v in (
            ("run_id", rid),
            ("chapter_id", cid),
            ("task_id", tid),
            ("issue_id", iid),
            ("final_id", fid),
        ):
            if v is not None:
                data[k] = str(v)
        if body is not None:
            data["body"] = body.model_dump(mode="json")
        result = store.invoke(
            operation,
            cookie,
            csrf,
            str(pid),
            data,
            request.headers.get("idempotency-key"),
            request.headers.get("x-expected-actor"),
        )
        meta = {"request_id": request.state.request_id}
        if operation in {
            "create",
            "generate",
            "generate_outline",
            "confirm",
            "confirm_chapter",
            "resolve_issue",
            "register_chapter_source",
            "review_chapter",
            "review_outline",
            "finalize",
            "review_final",
            "generate_components",
            "reject_final",
            "resolve_final_issue",
            "complete",
            "cancel",
        }:
            meta["idempotency_expires_at"] = result["expires_at"]
            if result["original_request_id"] != request.state.request_id:
                meta["original_request_id"] = result["original_request_id"]
            result = result["value"]
        if operation in {"list", "chapter_history"}:
            cursor = result.pop("next_cursor")
            meta.update(next_cursor=cursor, has_more=cursor is not None)
        return {"data": result, "meta": meta}

    @router.get("")
    def listing(
        request: Request,
        project_id: UUID,
        page_size: Annotated[int, Query(ge=1, le=100)] = 20,
        cursor: Annotated[str | None, Query(max_length=4096)] = None,
    ):
        return call(request, project_id, "list", query={"page_size": page_size, "cursor": cursor})

    @router.post("", status_code=202)
    def create(request: Request, response: Response, project_id: UUID, body: Create):
        result = call(request, project_id, "create", body=body)
        response.headers["Location"] = result["data"]["task"]["status_url"]
        return result

    @router.get("/{run_id}")
    def read(request: Request, project_id: UUID, run_id: UUID):
        return call(request, project_id, "read", rid=run_id)

    @router.get("/{run_id}/brief")
    def brief(request: Request, project_id: UUID, run_id: UUID):
        return call(request, project_id, "brief", rid=run_id)

    @router.post("/{run_id}/brief/action-preview")
    def brief_preview(request: Request, project_id: UUID, run_id: UUID, body: BriefPreview):
        return call(request, project_id, "preview_brief", rid=run_id, body=body)

    @router.patch("/{run_id}/brief")
    def edit_brief(request: Request, project_id: UUID, run_id: UUID, body: BriefEdit):
        return call(request, project_id, "edit_brief", rid=run_id, body=body)

    @router.get("/{run_id}/outline")
    def outline(request: Request, project_id: UUID, run_id: UUID):
        return call(request, project_id, "outline", rid=run_id)

    @router.post("/{run_id}/outline/action-preview")
    def outline_preview(
        request: Request,
        project_id: UUID,
        run_id: UUID,
        body: ConfirmPreview | ChapterGeneratePreview | OutlineEditPreview,
    ) -> dict[str, Any]:
        return call(request, project_id, "preview_outline", rid=run_id, body=body)

    @router.patch("/{run_id}/outline")
    def edit_outline(
        request: Request, project_id: UUID, run_id: UUID, body: OutlineEdit
    ) -> dict[str, Any]:
        return call(request, project_id, "edit_outline", rid=run_id, body=body)

    @router.post("/{run_id}/outline/review", status_code=202)
    def review_outline(
        request: Request, project_id: UUID, run_id: UUID, body: Generate
    ) -> dict[str, Any]:
        return call(request, project_id, "review_outline", rid=run_id, body=body)

    @router.post("/{run_id}/outline/confirm")
    def confirm(request: Request, project_id: UUID, run_id: UUID, body: Confirm):
        return call(request, project_id, "confirm", rid=run_id, body=body)

    @router.post("/{run_id}/outline/generate", status_code=202)
    def generate_outline(request: Request, project_id: UUID, run_id: UUID, body: Generate):
        return call(request, project_id, "generate_outline", rid=run_id, body=body)

    @router.get("/{run_id}/chapters/{chapter_id}")
    def chapter(
        request: Request,
        project_id: UUID,
        run_id: UUID,
        chapter_id: UUID,
        content_revision: Annotated[str | None, Query(min_length=1, max_length=128)] = None,
        history_mode: Literal["paged"] | None = None,
    ) -> dict[str, Any]:
        return call(
            request,
            project_id,
            "chapter",
            rid=run_id,
            cid=chapter_id,
            query={
                k: v
                for k, v in {
                    "content_revision": content_revision,
                    "history_mode": history_mode,
                }.items()
                if v is not None
            },
        )

    @router.get("/{run_id}/chapters/{chapter_id}/review-history")
    def chapter_history(
        request: Request,
        project_id: UUID,
        run_id: UUID,
        chapter_id: UUID,
        page_size: Annotated[int, Query(ge=1, le=100)] = 20,
        cursor: Annotated[str | None, Query(max_length=4096)] = None,
    ):
        return call(
            request,
            project_id,
            "chapter_history",
            rid=run_id,
            cid=chapter_id,
            query={"page_size": page_size, "cursor": cursor},
        )

    @router.patch("/{run_id}/chapters/{chapter_id}")
    def edit(request: Request, project_id: UUID, run_id: UUID, chapter_id: UUID, body: Edit):
        return call(request, project_id, "edit", rid=run_id, cid=chapter_id, body=body)

    @router.post("/{run_id}/chapters/{chapter_id}/issues/{issue_id}/resolve")
    def resolve_issue(
        request: Request,
        project_id: UUID,
        run_id: UUID,
        chapter_id: UUID,
        issue_id: UUID,
        body: ApplyIssue | IgnoreIssue,
    ):
        return call(
            request,
            project_id,
            "resolve_issue",
            rid=run_id,
            cid=chapter_id,
            iid=issue_id,
            body=body,
        )

    @router.post("/{run_id}/chapters/{chapter_id}/action-preview")
    def chapter_preview(
        request: Request,
        project_id: UUID,
        run_id: UUID,
        chapter_id: UUID,
        body: ChapterGeneratePreview | ConfirmPreview,
    ):
        return call(request, project_id, "preview_chapter", rid=run_id, cid=chapter_id, body=body)

    @router.post("/{run_id}/chapters/{chapter_id}/confirm")
    def confirm_chapter(
        request: Request, project_id: UUID, run_id: UUID, chapter_id: UUID, body: Confirm
    ):
        return call(request, project_id, "confirm_chapter", rid=run_id, cid=chapter_id, body=body)

    @router.post("/{run_id}/chapters/{chapter_id}/generate", status_code=202)
    def generate(
        request: Request, project_id: UUID, run_id: UUID, chapter_id: UUID, body: Generate
    ):
        return call(request, project_id, "generate", rid=run_id, cid=chapter_id, body=body)

    @router.post("/{run_id}/chapters/{chapter_id}/source")
    def register_chapter_source(
        request: Request, project_id: UUID, run_id: UUID, chapter_id: UUID, body: Revision
    ):
        return call(
            request, project_id, "register_chapter_source", rid=run_id, cid=chapter_id, body=body
        )

    @router.post("/{run_id}/chapters/{chapter_id}/review", status_code=202)
    def review_chapter(
        request: Request, project_id: UUID, run_id: UUID, chapter_id: UUID, body: Generate
    ):
        return call(request, project_id, "review_chapter", rid=run_id, cid=chapter_id, body=body)

    @router.post("/{run_id}/tasks/{task_id}/cancel")
    def cancel(request: Request, project_id: UUID, run_id: UUID, task_id: UUID, body: Cancel):
        return call(request, project_id, "cancel", rid=run_id, tid=task_id, body=body)

    @router.get("/{run_id}/finalization-preview")
    def finalization_preview(
        request: Request,
        project_id: UUID,
        run_id: UUID,
        model_selection: Annotated[str | None, Query(max_length=2048)] = None,
    ):
        query = {}
        if model_selection is not None:
            try:
                query["model_selection"] = ModelSelection.model_validate_json(
                    model_selection
                ).model_dump(mode="json")
            except ValueError:
                raise AccountError("VALIDATION_FIELD_INVALID", 422) from None
        return call(request, project_id, "finalization_preview", rid=run_id, query=query)

    @router.post("/{run_id}/finalize", status_code=202)
    def finalize(request: Request, project_id: UUID, run_id: UUID, body: Finalize):
        return call(request, project_id, "finalize", rid=run_id, body=body)

    @router.post("/{run_id}/complete")
    def complete(request: Request, project_id: UUID, run_id: UUID, body: Complete):
        return call(request, project_id, "complete", rid=run_id, body=body)

    @router.get("/{run_id}/finals/{final_id}/download", response_class=Response)
    def download(
        request: Request,
        project_id: UUID,
        run_id: UUID,
        final_id: UUID,
        expected_revision: Annotated[str | None, Query(max_length=128)] = None,
    ):
        markdown = call(
            request,
            project_id,
            "download_final",
            rid=run_id,
            fid=final_id,
            query={"expected_revision": expected_revision},
        )["data"]
        return Response(
            markdown.encode("utf-8"),
            media_type="text/markdown",
            headers={
                "Content-Disposition": f'attachment; filename="review-{final_id}.md"',
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )

    @router.get("/{run_id}/finals/{final_id}")
    def read_final(request: Request, project_id: UUID, run_id: UUID, final_id: UUID):
        return call(request, project_id, "read_final", rid=run_id, fid=final_id)

    @router.patch("/{run_id}/finals/{final_id}")
    def edit_final(request: Request, project_id: UUID, run_id: UUID, final_id: UUID, body: Edit):
        return call(request, project_id, "edit_final", rid=run_id, fid=final_id, body=body)

    @router.post("/{run_id}/finals/{final_id}/issues/{issue_id}/resolve")
    def resolve_final_issue(
        request: Request,
        project_id: UUID,
        run_id: UUID,
        final_id: UUID,
        issue_id: UUID,
        body: FinalIssueResolution,
    ):
        return call(
            request,
            project_id,
            "resolve_final_issue",
            rid=run_id,
            fid=final_id,
            iid=issue_id,
            body=body,
        )

    @router.post("/{run_id}/finals/{final_id}/action-preview")
    def component_preview(
        request: Request,
        project_id: UUID,
        run_id: UUID,
        final_id: UUID,
        body: ComponentPreview | RejectPreview,
    ):
        return call(
            request, project_id, "preview_final_action", rid=run_id, fid=final_id, body=body
        )

    @router.post("/{run_id}/finals/{final_id}/generate-components", status_code=202)
    def generate_components(
        request: Request, project_id: UUID, run_id: UUID, final_id: UUID, body: GenerateComponents
    ):
        return call(request, project_id, "generate_components", rid=run_id, fid=final_id, body=body)

    @router.post("/{run_id}/finals/{final_id}/reject")
    def reject_final(
        request: Request, project_id: UUID, run_id: UUID, final_id: UUID, body: Confirm
    ):
        return call(request, project_id, "reject_final", rid=run_id, fid=final_id, body=body)

    @router.post("/{run_id}/finals/{final_id}/review", status_code=202)
    def review_final(
        request: Request, project_id: UUID, run_id: UUID, final_id: UUID, body: Generate
    ):
        return call(request, project_id, "review_final", rid=run_id, fid=final_id, body=body)

    return router
