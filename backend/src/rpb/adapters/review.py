"""Authenticated Review commands. Project row locks order admission with publication."""

import copy
import secrets
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import sqlalchemy as sa

from rpb.adapters.knowledge_baseline_papers import content_digest
from rpb.adapters.knowledge_evidence_tables import evidence
from rpb.adapters.knowledge_query_scope import dependency_allowed
from rpb.adapters.knowledge_read import latest_published
from rpb.adapters.llm import event_record, public_error, require_revision
from rpb.adapters.research_turns import stamp
from rpb.adapters.review_brief import brief_impact
from rpb.adapters.review_execution import ReviewExecution
from rpb.adapters.review_final import (
    completed_markdown,
    confirmed_sources,
    current_final,
    final_citation_advice,
    final_view,
    preview_revision,
    saved_bibliography,
    source_revisions,
)
from rpb.adapters.review_outline_edit import apply_outline_edit, outline_changes
from rpb.adapters.review_outline_impact import outline_impact
from rpb.adapters.review_protection import (
    check_edited_markers,
    confirmation,
    protected,
    review_access_snapshot,
    review_issues,
    verify,
    write_content,
)
from rpb.adapters.review_tables import commands, runs, tasks
from rpb.adapters.runs import page
from rpb.adapters.search_terms import classification, load, save
from rpb.modules.account_config.application.ports import AccountError

ACTIVE = ("queued", "running")

RUN_WRITES = {
    "cancel",
    "complete",
    "confirm",
    "confirm_chapter",
    "edit",
    "edit_brief",
    "edit_final",
    "edit_outline",
    "review_outline",
    "finalize",
    "generate",
    "generate_components",
    "generate_outline",
    "reject_final",
    "register_chapter_source",
    "resolve_final_issue",
    "resolve_issue",
    "review_chapter",
    "review_final",
}


def source(conn: sa.Connection, project: Mapping[str, Any], identity: str, now: datetime) -> None:
    state = load(conn, project)
    if identity in state["sources"]:
        raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
    state["sources"][identity] = {
        "content": {},
        "classification": {
            "source": {
                "project_id": str(project["id"]),
                "source_id": identity,
                "content_revision": identity,
            },
            "classification": "private",
            "confirmation_status": "unconfirmed",
            "revision": str(uuid4()),
            "confirmation": None,
            "provenance": {
                "kind": "historical_input",
                "submission_scope_id": None,
                "dependency_status": "complete",
            },
        },
    }
    state.update(revision=str(uuid4()), updated_at=stamp(now))
    save(conn, project, state)


def review_dependencies(state, chapter):
    """Use the retained generation lineage, never the list of cited evidence."""
    lineage = state.get("chapter_dependencies", {}).get(chapter["id"])
    if not isinstance(lineage, dict):
        raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
    refs = lineage.get("source_revisions")
    identities = lineage.get("source_ids")
    if (
        not isinstance(refs, dict)
        or not refs
        or not isinstance(identities, list)
        or sorted(identities) != sorted(refs)
    ):
        raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
    refs = dict(refs)
    if chapter["content"]["content_state"] == "manual_edit":
        revision = chapter["revision"]
        if chapter.get("review_source_id") != revision:
            raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
        refs[revision] = revision
    return {"source_ids": sorted(refs), "source_revisions": refs}


def outline_input_dependencies(
    state: dict[str, Any],
    materials: dict[str, Any],
    actor: UUID,
    project: Mapping[str, Any],
    chapter_deps: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Authorize the saved brief, current plan, and any separately read chapter body."""
    sid = state["brief_source_id"]
    lineages = [
        {"source_ids": [sid], "source_revisions": {sid: sid}},
        state.get("outline_dependencies"),
    ]
    if chapter_deps is not None:
        lineages.append(chapter_deps)
    revisions: dict[str, str] = {}
    for lineage in lineages:
        if not isinstance(lineage, dict):
            raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
        try:
            allowed = dependency_allowed(lineage, materials, actor, project)
        except ValueError:
            allowed = False
        if not allowed:
            raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
        # Each input matches the current material revision; shared IDs therefore agree.
        revisions.update(lineage["source_revisions"])
    return {"source_ids": sorted(revisions), "source_revisions": revisions}


def task_view(job: Mapping[str, Any] | sa.RowMapping) -> dict[str, Any]:
    data = job["data"]
    ids = {
        k: str(job[k]) for k in ("project_id", "run_id", "id", "attempt_id", "knowledge_version_id")
    }
    run_url = f"/api/v1/projects/{ids['project_id']}/review-runs/{ids['run_id']}"
    target_type = "review_chapter" if job["chapter_id"] else "review_outline"
    target = {
        "type": "review_run" if data["initial"] else target_type,
        "id": str(job["chapter_id"] or job["run_id"]),
    }
    product = (
        run_url + "/chapters/" + str(job["chapter_id"])
        if job["chapter_id"]
        else run_url + "/outline"
    )
    if data.get("final_id"):
        target_final = (
            data.get("previous_final_id") if job["operation"] == "finalize" else data["final_id"]
        )
        target_type = "review_final" if target_final else "review_run"
        target = {
            "type": target_type,
            "id": target_final or ids["run_id"],
        }
        product = run_url + "/finals/" + data["final_id"]
    refs = (
        [
            {
                "type": "review_final" if data.get("final_id") else target_type,
                "id": data.get("final_id") or target["id"],
                "url": product,
            }
        ]
        if job["status"] == "succeeded"
        else []
    )
    base = "/api/v1/tasks/" + ids["id"]
    return {
        "task_id": ids["id"],
        "attempt_id": ids["attempt_id"],
        "project_id": ids["project_id"],
        "operation_id": "Review.Create"
        if data["initial"]
        else {
            "chapter_review": "Review.ReviewChapter",
            "outline_review": "Review.ReviewOutline",
            "finalize": "Review.Finalize",
            "final_review": "Review.ReviewFinal",
            "final_components": "Review.RegenerateFinalComponents",
            "outline": "Review.GenerateOutline",
            "chapter": "Review.GenerateChapter",
        }[job["operation"]],
        "target": target,
        "knowledge_version_id": ids["knowledge_version_id"],
        "execution_status": job["status"],
        "revision": data["revision"],
        "status_url": base,
        "events_url": base + "/events",
        "cancel_url": run_url + "/tasks/" + ids["id"] + "/cancel"
        if job["status"] in ACTIVE
        else None,
        "created_at": stamp(job["created_at"]),
        "updated_at": data["events"][-1]["occurred_at"],
        "started_at": data.get("started_at"),
        "finished_at": data.get("finished_at"),
        "stage": job["operation"],
        "business_state": {
            "target_type": target["type"],
            "target_id": target["id"],
            "state": job["status"],
            "revision": data["revision"],
        },
        "waiting_items": [],
        "result_refs": refs,
        "cancel_requested_at": data.get("cancelled_at"),
        "error": data.get("error"),
        "warnings": [],
        "event_cursor": data["events"][-1]["cursor"],
        "partial_result_ref": None,
        "target_location": {
            "parent_type": "project" if data["initial"] else "review_run",
            "parent_id": ids["project_id"] if data["initial"] else ids["run_id"],
            "read_url": run_url
            if target["type"] == "review_run"
            else (
                run_url + "/finals/" + target["id"] if target["type"] == "review_final" else product
            ),
        },
        "material_use_notices": [],
    }


def update_task(conn, job, status, now, error=None):
    data = dict(job["data"])
    revision = uuid4()
    event = event_record(status, revision, now)
    data.update(revision=str(revision), events=[*data["events"], event])
    if status == "running":
        data.update(started_at=stamp(now), lease_until=stamp(now + timedelta(hours=1)))
    else:
        data["finished_at"] = stamp(now)
        if status == "cancelled":
            data["cancelled_at"] = stamp(now)
        if error:
            data["error"] = dict(public_error(error), message="综述生成未完成。")
    row = dict(job, status=status, data=data)
    view = task_view(row)
    if status in ACTIVE:
        event.update(
            event_type="status",
            event_payload={
                "execution_status": status,
                "stage": job["operation"],
                "business_state": view["business_state"],
            },
        )
    else:
        event.update(
            event_type="done",
            event_payload={"execution_status": status, "result_refs": view["result_refs"]},
        )
    conn.execute(tasks.update().where(tasks.c.id == job["id"]).values(status=status, data=data))
    return row


def active_receipt(conn, receipt):
    # Create and cancel wrap the handle. Stage generation returns the handle directly.
    value = receipt["value"]
    handle = value.get("task") or value
    task_id = handle.get("task_id")
    return bool(
        task_id
        and conn.scalar(
            sa.select(tasks.c.id).where(tasks.c.id == UUID(task_id), tasks.c.status.in_(ACTIVE))
        )
    )


def row_for(
    conn: sa.Connection, table: sa.Table, condition: sa.ColumnElement[bool]
) -> dict[str, Any]:
    row = conn.execute(sa.select(table).where(condition)).mappings().first()
    if row is None:
        raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
    return dict(row)


def run_jobs(conn: sa.Connection, run: Mapping[str, Any]) -> Sequence[sa.RowMapping]:
    return (
        conn.execute(
            sa.select(tasks)
            .where(tasks.c.run_id == run["id"])
            .order_by(tasks.c.created_at, tasks.c.id)
        )
        .mappings()
        .all()
    )


def brief_view(conn, project, run_id):
    run = row_for(
        conn, runs, sa.and_(runs.c.project_id == project["id"], runs.c.id == UUID(run_id))
    )
    state = run["data"]
    revision = state["brief_source_id"]
    brief_version = state.get("brief_version")
    author = state.get("brief_author")
    if brief_version is None:
        # Original Runs freeze the creating version and actor on their initial task.
        initial = conn.execute(
            sa.select(tasks.c.knowledge_version_id, tasks.c.owner_id).where(
                tasks.c.run_id == run["id"], tasks.c.data["initial"].as_boolean()
            )
        ).first()
        if initial is None:
            raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
        brief_version, author = map(str, initial)
    return {
        **{key: state[key] for key in ("topic", "scope", "requirements")},
        "revision": revision,
        "knowledge_version_id": brief_version,
        "trace": {
            "actor_id": author,
            "at": state.get("brief_edited_at", stamp(run["created_at"])),
            "source_action": "Review.EditBrief"
            if state.get("brief_edited_at")
            else "Review.Create",
            "content_revision": revision,
        },
        "expanded_brief": state.get("expanded_brief"),
        **(
            {"expanded_brief_source_revision": state["expanded_brief_source_revision"]}
            if state.get("expanded_brief_source_revision")
            else {}
        ),
    }


def supported_outline(conn, run):
    state = run["data"]
    outline = state["outline"]
    support = state.get("outline_support")
    if not outline or not support or support["revision"] != outline["revision"]:
        return outline
    groups = support["chapters"]
    ids = {UUID(value) for group in groups.values() for value in group}
    rows = (
        conn.execute(
            sa.select(evidence.c.id, evidence.c.body, evidence.c.body_digest).where(
                evidence.c.project_id == run["project_id"],
                evidence.c.knowledge_version_id == UUID(support["version"]),
                evidence.c.id.in_(ids),
            )
        )
        if ids
        else ()
    )
    registered = {
        str(identity): ref
        for identity, ref, digest in rows
        if ref.get("id") == str(identity)
        and ref.get("project_id") == str(run["project_id"])
        and ref.get("knowledge_version_id") == support["version"]
        and content_digest(ref) == digest
    }
    return dict(
        outline,
        support_version=support["version"],
        chapter_support={
            entry["id"]: [registered[i] for i in groups.get(entry["id"], ()) if i in registered]
            for entry in outline["chapters"]
        },
    )


def run_view(conn, run, latest):
    data = run["data"]
    jobs = run_jobs(conn, run)
    outline = data["outline"]
    return {
        "id": str(run["id"]),
        "project_id": str(run["project_id"]),
        "revision": str(run["revision"]),
        "created_at": stamp(run["created_at"]),
        "updated_at": stamp(run["updated_at"]),
        **{k: data[k] for k in ("topic", "scope", "requirements", "brief_source_id")},
        "brief_revision": data["brief_source_id"],
        "latest_knowledge_version_id": str(latest),
        "last_execution_knowledge_version_id": str(jobs[-1]["knowledge_version_id"])
        if jobs
        else None,
        "lifecycle_status": "succeeded"
        if data.get("completion")
        else "running"
        if any(j["status"] in ACTIVE for j in jobs)
        else "waiting_user",
        "phase": "final"
        if current_final(data)
        else "chapters"
        if outline and outline["confirmed_revision"]
        else "outline",
        "outline": supported_outline(conn, run),
        "retained_chapters": [
            {
                "id": ch["id"],
                "title": ch["title"],
                **(
                    {"review_count": len(ch["review_history"])}
                    if len(ch.get("review_history", [])) > 20
                    else {}
                ),
            }
            for ch in data.get("retired_chapters", {}).values()
            if ch.get("content")
        ],
        "chapter_summaries": [
            {
                **{k: c[k] for k in ("id", "revision", "title", "required", "confirmed_revision")},
                **(
                    {"review_count": len(c["review_history"])}
                    if len(c.get("review_history", [])) > 20
                    else {}
                ),
                "brief_reconfirmation_required": c.get("brief_reconfirmation_required", False),
                "outline_reconfirmation_required": c.get("outline_reconfirmation_required", False),
            }
            for c in data["chapters"].values()
        ],
        "current_final_id": data.get("current_final_id"),
        "rejected_finals": [
            {
                "id": final["id"],
                "revision": final["revision"],
                "acceptance": "rejected",
                "actor_id": final.get("rejected_by"),
                "at": final.get("rejected_at"),
                "source_action": "Review.RejectFinal",
                "content_state": final["content"]["content_state"],
            }
            for final in data.get("finals", {}).values()
            if final["acceptance"] == "rejected"
        ],
        "tasks": [task_view(j) for j in jobs],
        "available_actions": [],
    }


def chapter_history_summary(chapter):
    history = chapter.get("review_history", [])
    if len(history) <= 20:
        return chapter
    current = []
    for record in history:
        if record["content_revision"] == chapter["revision"]:
            issues = [issue for issue in record["issues"] if issue.get("omitted_evidence")]
            if issues or (record is history[-1] and record.get("incomplete")):
                current.append(dict(record, issues=issues))
    return dict(chapter, review_history=current, review_count=len(history))


def chapter_preview(conn, project, actor, state, chapter_id):
    saved = state.get("chapter_previews", {}).get(chapter_id)
    if (
        not saved
        or saved["owner"] != str(actor)
        or saved["epoch"] != str(project["authority_epoch"])
    ):
        return {}
    try:
        if not dependency_allowed(saved["dependencies"], load(conn, project), actor, project):
            return {}
        verify_chapter_references(conn, project["id"], saved["draft"])
    except ValueError, AccountError:
        # A revoked preview must not block access to the user's original chapter.
        return {}
    return {"unverified_draft": saved["draft"]}


def verify_chapter_references(
    conn: sa.Connection, project_id: UUID, chapter: dict[str, Any]
) -> None:
    grouped = {}
    if chapter["evidence"]:
        grouped[chapter["knowledge_version_id"]] = list(chapter["evidence"])
    for review in chapter.get("review_history", []):
        for issue in review["issues"]:
            refs = issue.get("omitted_evidence", [])
            if refs:
                grouped.setdefault(review["knowledge_version_id"], []).extend(refs)
    for version, refs in grouped.items():
        registered = conn.scalars(
            sa.select(evidence.c.body).where(
                evidence.c.project_id == project_id,
                evidence.c.knowledge_version_id == UUID(version),
                evidence.c.id.in_([UUID(ref["id"]) for ref in refs]),
            )
        )
        by_id = {ref["id"]: ref for ref in registered}
        if any(by_id.get(ref["id"]) != ref for ref in refs):
            raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)


def reviewed_chapter_revision(
    conn: sa.Connection, project_id: UUID, run_id: str, chapter_id: str, revision: str
) -> dict[str, Any]:
    run = row_for(conn, runs, sa.and_(runs.c.project_id == project_id, runs.c.id == UUID(run_id)))
    state = run["data"]
    owner = state["chapters"].get(chapter_id) or state.get("retired_chapters", {}).get(chapter_id)
    reviews = [
        review
        for review in (owner or {}).get("review_history", [])
        if review["content_revision"] == revision
    ]
    if not reviews:
        raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
    snapshot = (
        owner
        if owner["revision"] == revision
        else next(
            (
                old
                for old in state.get("archive", [])
                if old["id"] == owner["id"] and old["revision"] == revision
            ),
            None,
        )
    )
    if snapshot is None:
        raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
    view = dict(snapshot, review_history=reviews, confirmations=[])
    verify_chapter_references(conn, project_id, view)
    return view


def verify_final_references(conn, project_id, final):
    grouped = {}
    for ref in final["references"]:
        grouped.setdefault(ref["knowledge_version_id"], []).append(ref)
    for version, refs in grouped.items():
        verify_chapter_references(
            conn, project_id, {"knowledge_version_id": version, "evidence": refs}
        )


def persist(conn: sa.Connection, run: dict[str, Any], now: datetime) -> None:
    run.update(revision=uuid4(), updated_at=now)
    conn.execute(
        runs.update()
        .where(runs.c.id == run["id"])
        .values(data=run["data"], revision=run["revision"], updated_at=now)
    )


class ReviewStore(ReviewExecution):
    def __init__(self, terms):
        self.terms, self.account = terms, terms.account

    def invoke(self, operation, token, csrf, target, data, key, expected_actor=None):
        writable = operation == "create" or operation in RUN_WRITES or operation == "preview_brief"
        with self.account.authorized_connection(token, csrf) as (conn, actor):
            if expected_actor and str(actor) != expected_actor:
                raise AccountError("AUTH_SESSION_INVALID", 401)
            if operation in {"task", "events"}:
                pid = conn.scalar(sa.select(tasks.c.project_id).where(tasks.c.id == UUID(target)))
                if not pid:
                    raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
                self.terms.project(conn, actor, pid)
                job = row_for(conn, tasks, tasks.c.id == UUID(target))
                return (
                    {"view": task_view(job), "events": job["data"]["events"]}
                    if operation == "events"
                    else task_view(job)
                )
            project = self.terms.project(
                conn,
                actor,
                UUID(target),
                writable or operation in {"preview_outline", "preview_final_action"},
            )
            if operation in {"brief", "edit_brief", "preview_brief"}:
                if operation == "brief":
                    return brief_view(conn, project, data["run_id"])
                return self.brief_edit(conn, project, actor, operation, data, datetime.now(UTC))
            if operation == "chapter_history":
                run = row_for(
                    conn,
                    runs,
                    sa.and_(runs.c.project_id == project["id"], runs.c.id == UUID(data["run_id"])),
                )
                state = run["data"]
                cid = data["chapter_id"]
                chapter = state["chapters"].get(cid) or state.get("retired_chapters", {}).get(cid)
                if not chapter:
                    raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
                history = chapter.get("review_history", [])
                result = page(
                    list(reversed(history)),
                    data,
                    load(conn, project)["cursor_secret"],
                    [str(actor), target, data["run_id"], cid, "review_history"],
                )
                verify_chapter_references(
                    conn, project["id"], {"evidence": [], "review_history": result["items"]}
                )
                return dict(result, total=len(history))
            if operation == "chapter" and "content_revision" in data:
                return reviewed_chapter_revision(
                    conn,
                    project["id"],
                    data["run_id"],
                    data["chapter_id"],
                    data["content_revision"],
                )
            current = latest_published(conn, project["id"])["id"]
            if operation == "list":
                rows = conn.execute(
                    sa.select(runs)
                    .where(runs.c.project_id == project["id"])
                    .order_by(runs.c.created_at.desc(), runs.c.id.desc())
                ).mappings()
                return page(
                    [run_view(conn, row, current) for row in rows],
                    data,
                    load(conn, project)["cursor_secret"],
                    [str(actor), target, "review-runs"],
                )
            now = datetime.now(UTC)
            use_receipt = writable and operation not in {"edit", "edit_final", "edit_outline"}
            if use_receipt:
                if (
                    not key
                    or not 16 <= len(key) <= 128
                    or not all(32 <= ord(c) <= 126 for c in key)
                ):
                    raise AccountError("VALIDATION_BAD_REQUEST", 400)
                scope = "/".join(
                    [
                        operation,
                        data.get("run_id", ""),
                        data.get("chapter_id", ""),
                        data.get("task_id", data.get("issue_id", "")),
                        *([data["final_id"]] if "final_id" in data else []),
                    ]
                )
                receipt_key = {
                    "project_id": project["id"],
                    "actor_id": actor,
                    "scope": scope,
                    "key": key,
                }
                selector = sa.and_(*(commands.c[k] == v for k, v in receipt_key.items()))
                fingerprint = content_digest(data.get("body", {}))
                old = conn.execute(sa.select(commands).where(selector)).mappings().first()
                if old and (old["expires_at"] > now or active_receipt(conn, old["result"])):
                    if old["fingerprint"] != fingerprint:
                        raise AccountError("STATE_IDEMPOTENCY_CONFLICT", 409)
                    if operation == "resolve_final_issue":
                        self._perform(conn, actor, project, current, "read_final", data, now)
                        verify_final_references(conn, project["id"], old["result"]["value"])
                    return old["result"]
                if old:
                    conn.execute(commands.delete().where(selector))
            value = self._perform(conn, actor, project, current, operation, data, now)
            if not use_receipt:
                return value
            expires = now + timedelta(hours=48)
            result = {
                "value": value,
                "original_request_id": data["request_id"],
                "expires_at": stamp(expires),
            }
            conn.execute(
                commands.insert().values(
                    **receipt_key, fingerprint=fingerprint, result=result, expires_at=expires
                )
            )
            return result

    def brief_edit(self, conn, project, actor, operation, data, now):
        run = row_for(
            conn,
            runs,
            sa.and_(runs.c.project_id == project["id"], runs.c.id == UUID(data["run_id"])),
        )
        state = run["data"]
        body = data["body"]
        current = brief_view(conn, project, data["run_id"])
        require_revision(current["revision"], body.get("expected_revision"))
        if state.get("completion"):
            raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
        if conn.scalar(
            sa.select(tasks.c.id)
            .where(tasks.c.run_id == run["id"], tasks.c.status.in_(ACTIVE))
            .limit(1)
        ):
            raise AccountError("LOCK_CONTENT_BUSY", 409)
        values = body.get("proposed_changes", body)
        changes = {
            key: values[key]
            for key in ("topic", "scope", "requirements")
            if values.get(key) is not None and values[key] != current[key]
        }
        if not changes:
            raise AccountError("VALIDATION_FIELD_INVALID", 422)
        if operation == "preview_brief":
            return brief_impact(run, current, actor, changes, project["authority_epoch"])
        token = body.get("confirmation_token")
        if state["outline"] and not token:
            raise AccountError("STATE_CONFIRMATION_REQUIRED", 409)
        if token:
            brief_impact(run, current, actor, changes, project["authority_epoch"], token=token)
        if body["acknowledged_risk_ids"]:
            raise AccountError("VALIDATION_FIELD_INVALID", 422)
        revision = str(uuid4())
        source(conn, project, revision, now)
        state.setdefault("brief_history", []).append(current)
        if current["expanded_brief"] is not None:
            state.setdefault("expanded_brief_source_revision", current["revision"])
        state.update(changes)
        state.update(
            brief_source_id=revision,
            brief_version=current["knowledge_version_id"],
            brief_author=str(actor),
            brief_edited_at=stamp(now),
        )
        for target in [state["outline"], *state["chapters"].values()]:
            if target and target["confirmed_revision"]:
                target.update(confirmed_revision=None, brief_reconfirmation_required=True)
        persist(conn, run, now)
        return brief_view(conn, project, data["run_id"])

    def _perform(self, conn, actor, project, version, op, data, now):
        body = data.get("body", {})
        if op == "create":
            ident = str(uuid4())
            run = dict(
                id=uuid4(),
                project_id=project["id"],
                revision=uuid4(),
                created_at=now,
                updated_at=now,
                data={
                    **{k: body.get(k, "") for k in ("topic", "scope", "requirements")},
                    "brief_source_id": ident,
                    "brief_version": str(version),
                    "brief_author": str(actor),
                    "secret": secrets.token_hex(32),
                    "outline": None,
                    "chapters": {},
                    "archive": [],
                },
            )
            source(conn, project, ident, now)
            conn.execute(runs.insert().values(**run))
            task = self.enqueue(conn, actor, project, run, version, body, now, initial=True)
            return {"run": run_view(conn, run, version), "task": task}
        run = row_for(
            conn,
            runs,
            sa.and_(runs.c.project_id == project["id"], runs.c.id == UUID(data["run_id"])),
        )
        state = run["data"]
        outline = state["outline"]
        if op == "read":
            return run_view(conn, run, version)
        if state.get("completion") and op in RUN_WRITES | {
            "preview_outline",
            "preview_chapter",
            "preview_final_action",
        }:
            raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
        if outline and op in (RUN_WRITES - {"cancel"}) | {
            "preview_outline",
            "preview_chapter",
            "preview_final_action",
        }:
            replacing = conn.scalar(
                sa.select(tasks.c.id)
                .where(
                    tasks.c.run_id == run["id"],
                    tasks.c.operation == "outline",
                    tasks.c.status.in_(ACTIVE),
                )
                .limit(1)
            )
            if replacing:
                raise AccountError("LOCK_CONTENT_BUSY", 409)
        if op == "complete":
            return self.complete_run(conn, actor, project, version, run, body, now)
        if op == "download_final":
            final = current_final(state)
            if not final or final["id"] != data["final_id"] or final["acceptance"] != "accepted":
                raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
            require_revision(final["revision"], data.get("expected_revision"))
            verify_final_references(conn, project["id"], final)
            return final["content"]["content"]
        if op in {
            "preview_final_action",
            "reject_final",
            "generate_components",
            "finalization_preview",
            "finalize",
            "read_final",
            "review_final",
            "edit_final",
            "resolve_final_issue",
        }:
            return self.final_operation(conn, actor, project, version, run, op, data, now)
        if op == "cancel":
            job = row_for(
                conn,
                tasks,
                sa.and_(tasks.c.run_id == run["id"], tasks.c.id == UUID(data["task_id"])),
            )
            require_revision(job["data"]["revision"], body.get("expected_revision"))
            if job["status"] not in ACTIVE or str(job["attempt_id"]) != body["attempt_id"]:
                raise AccountError("STATE_NOT_CANCELLABLE", 409)
            job = update_task(conn, job, "cancelled", now)
            persist(conn, run, now)
            return {
                "resource_id": str(run["id"]),
                "revision": str(run["revision"]),
                "task": task_view(job),
            }
        if op == "generate_outline" or (op == "preview_outline" and body["action"] == "generate"):
            if outline is None:
                if op == "preview_outline":
                    raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
                require_revision(run["revision"], body.get("expected_revision"))
                task = self.enqueue(conn, actor, project, run, version, body, now)
            else:
                require_revision(outline["revision"], body.get("expected_revision"))
                if any(job["status"] in ACTIVE for job in run_jobs(conn, run)):
                    raise AccountError("LOCK_CONTENT_BUSY", 409)
                model = body.get("proposed_changes", body)["model_selection"]
                args = (
                    run,
                    actor,
                    "generate",
                    version,
                    {"model_selection": model},
                    project["authority_epoch"],
                    state["chapters"],
                )
                if op == "preview_outline":
                    return outline_impact(*args)
                if not body.get("confirmation_token"):
                    raise AccountError("STATE_CONFIRMATION_REQUIRED", 409)
                proof = outline_impact(*args, token=body["confirmation_token"])
                if body["acknowledged_risk_ids"]:
                    raise AccountError("VALIDATION_FIELD_INVALID", 422)
                brief_id = state["brief_source_id"]
                if not dependency_allowed(
                    {"source_ids": [brief_id], "source_revisions": {brief_id: brief_id}},
                    load(conn, project),
                    actor,
                    project,
                ):
                    raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
                task = self.enqueue(
                    conn,
                    actor,
                    project,
                    run,
                    version,
                    body,
                    now,
                    outline_replacement=proof["impact_revision"],
                )
            persist(conn, run, now)
            return task
        if outline is None:
            raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
        if op == "edit_outline" or (op == "preview_outline" and body["action"] == "edit"):
            require_revision(outline["revision"], body.get("expected_revision"))
            if project["status"] != "active":
                raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
            if any(job["status"] in ACTIVE for job in run_jobs(conn, run)):
                raise AccountError("LOCK_CONTENT_BUSY", 409)
            changes, affected = outline_changes(outline, body.get("proposed_changes", body))
            args = (
                run,
                actor,
                "edit",
                outline["knowledge_version_id"],
                changes,
                project["authority_epoch"],
                affected,
            )
            if op == "preview_outline":
                return outline_impact(*args)
            token = body.get("confirmation_token")
            if not token and (
                outline["content_state"] in {"manual_edit", "manual_confirm"}
                or any(state["chapters"][key]["confirmed_revision"] for key in affected)
            ):
                raise AccountError("STATE_CONFIRMATION_REQUIRED", 409)
            if token:
                outline_impact(*args, token=token)
            if body["acknowledged_risk_ids"]:
                raise AccountError("VALIDATION_FIELD_INVALID", 422)
            revision = str(uuid4())
            source(conn, project, revision, now)
            apply_outline_edit(state, changes, affected, revision, actor, now)
            persist(conn, run, now)
            return dict(outline, confirmations=[])
        if op == "review_outline":
            require_revision(outline["revision"], body.get("expected_revision"))
            deps = outline_input_dependencies(state, load(conn, project), actor, project)
            task = self.enqueue(conn, actor, project, run, version, body, now, review_deps=deps)
            persist(conn, run, now)
            return task
        risks = sorted({x for c in outline["chapters"] for x in c["risk_codes"]})
        outline_args = (
            run,
            outline,
            actor,
            "confirm",
            outline["knowledge_version_id"],
            {"assessment": outline.get("assessment_id")} if outline.get("assessment_id") else {},
        )
        if op == "outline":
            return dict(
                supported_outline(conn, run),
                confirmations=[confirmation(*outline_args, risks=risks)]
                if not outline["confirmed_revision"] and not outline.get("assessment_required")
                else [],
            )
        if op in {"preview_outline", "confirm"}:
            require_revision(outline["revision"], body.get("expected_revision"))
            if outline["confirmed_revision"] or outline.get("assessment_required"):
                raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
            if op == "preview_outline":
                return confirmation(*outline_args, risks=risks)
            verify(outline_args, body, risks)
            outline["confirmed_revision"] = outline["revision"]
            if outline.get("content_state") != "manual_edit":
                outline["content_state"] = "manual_confirm"
            if outline.pop("brief_reconfirmation_required", False) and state.get("confirmation"):
                state.setdefault("outline_confirmation_history", []).append(state["confirmation"])
            state["confirmation"] = {
                "brief_revision": state["brief_source_id"],
                "actor_id": str(actor),
                "revision": outline["revision"],
                "at": stamp(now),
                "knowledge_version_id": outline["knowledge_version_id"],
                "risks": risks,
                **(
                    {"assessment_id": outline["assessment_id"]}
                    if outline.get("assessment_id")
                    else {}
                ),
            }
            persist(conn, run, now)
            return dict(outline, confirmations=[])
        chapter = state["chapters"].get(data["chapter_id"])
        if chapter is None and op == "chapter":
            old = state.get("retired_chapters", {}).get(data["chapter_id"])
            if old is not None:
                if data.get("history_mode") == "paged":
                    old = chapter_history_summary(old)
                verify_chapter_references(conn, project["id"], old)
                return dict(old, confirmations=[])
        if chapter is None:
            raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
        if op == "chapter" and data.get("history_mode") == "paged":
            chapter = chapter_history_summary(chapter)
        busy = any(
            j["status"] in ACTIVE and str(j["chapter_id"]) == chapter["id"]
            for j in run_jobs(conn, run)
        )
        confirm_args = (run, chapter, actor, "confirm", chapter["knowledge_version_id"], {})
        can_confirm = (
            chapter["content"] is not None
            and not chapter["confirmed_revision"]
            and outline["confirmed_revision"]
            and project["status"] == "active"
            and not state.get("completion")
            and not busy
        )
        # Only return a chapter or a token when its evidence belongs to this scope.
        if op in {
            "chapter",
            "edit",
            "confirm_chapter",
            "resolve_issue",
            "register_chapter_source",
            "review_chapter",
        } or (op == "preview_chapter" and body["action"] == "confirm"):
            verify_chapter_references(conn, project["id"], chapter)
        if op == "chapter":
            proofs = [confirmation(*confirm_args)] if can_confirm else []
            return dict(
                chapter,
                confirmations=proofs,
                **chapter_preview(conn, project, actor, state, chapter["id"]),
            )
        if not outline["confirmed_revision"]:
            raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
        require_revision(chapter["revision"], body.get("expected_revision"))
        if busy:
            raise AccountError("LOCK_CONTENT_BUSY", 409)
        if op == "register_chapter_source":
            if not chapter["content"] or chapter["content"]["content_state"] != "manual_edit":
                raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
            revision = chapter["revision"]
            if chapter.get("review_source_id") != revision:
                inherited = review_dependencies(state, dict(chapter, review_source_id=revision))
                materials = load(conn, project)
                for identity, content_revision in inherited["source_revisions"].items():
                    if identity == revision:
                        continue
                    try:
                        record = classification(materials, project, identity)
                    except AccountError:
                        raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409) from None
                    if record["source"]["content_revision"] != content_revision:
                        raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
                source(conn, project, revision, now)
                chapter["review_source_id"] = revision
                persist(conn, run, now)
            return dict(chapter, confirmations=[confirmation(*confirm_args)] if can_confirm else [])
        if op == "review_chapter":
            if not chapter["content"]:
                raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
            deps = review_dependencies(state, chapter)
            task = self.enqueue(
                conn, actor, project, run, version, body, now, chapter=chapter, review_deps=deps
            )
            persist(conn, run, now)
            return task
        if op == "confirm_chapter" or (op == "preview_chapter" and body["action"] == "confirm"):
            if not can_confirm:
                raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
            if op == "preview_chapter":
                return confirmation(*confirm_args)
            verify(confirm_args, body)
            chapter.pop("brief_reconfirmation_required", None)
            chapter.pop("outline_reconfirmation_required", None)
            chapter["confirmed_revision"] = chapter["revision"]
            if chapter["content"]["content_state"] == "agent_draft":
                chapter["content"]["content_state"] = "manual_confirm"
            state.setdefault("chapter_confirmations", []).append(
                {
                    "brief_revision": state["brief_source_id"],
                    "chapter_id": chapter["id"],
                    "revision": chapter["revision"],
                    "knowledge_version_id": chapter["knowledge_version_id"],
                    "actor_id": str(actor),
                    "at": stamp(now),
                }
            )
            persist(conn, run, now)
            return dict(chapter, confirmations=[])
        issue = None
        if op == "resolve_issue":
            match = next(
                (
                    (review, item)
                    for review in chapter["review_history"]
                    for item in review["issues"]
                    if item["id"] == data["issue_id"]
                ),
                None,
            )
            if match is None:
                raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
            assessment, issue = match
            require_revision(issue["revision"], body["issue_revision"])
            require_revision(chapter["revision"], issue["source_revision"])
            if issue["resolution"] != "open":
                raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
            if body["action"] == "ignore":
                issue.update(
                    revision=str(uuid4()),
                    resolution="ignored",
                    actor_id=str(actor),
                    resolved_at=stamp(now),
                )
                persist(conn, run, now)
                return dict(
                    chapter, confirmations=[confirmation(*confirm_args)] if can_confirm else []
                )

        if op in {"edit", "resolve_issue"}:
            if chapter["content"] is None:
                raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
            state["archive"].append(copy.deepcopy(chapter))
            if issue is None:
                write_content(chapter, body["markdown"], actor, "Review.EditChapter", stamp(now))
            else:
                issue.update(
                    revision=str(uuid4()),
                    resolution="applied",
                    actor_id=str(actor),
                    resolved_at=stamp(now),
                )
                write_content(
                    chapter,
                    body["replacement_markdown"],
                    actor,
                    "Review.ResolveChapterIssue",
                    stamp(now),
                )
                # A saved application may incorporate language produced by a separate
                # assessment, so retain its actual inputs alongside the chapter's lineage.
                assessed = state.get("chapter_review_dependencies", {}).get(assessment["id"])
                if assessed:
                    existing = state.get("chapter_dependencies", {}).get(chapter["id"])
                    if existing:
                        old = existing["source_revisions"]
                        new = assessed["source_revisions"]
                        if any(old[k] != new[k] for k in old.keys() & new.keys()):
                            state["chapter_dependencies"].pop(chapter["id"])
                        else:
                            refs = old | new
                            state["chapter_dependencies"][chapter["id"]] = {
                                "source_ids": sorted(refs),
                                "source_revisions": refs,
                            }
            check_edited_markers(chapter)
            source(conn, project, chapter["revision"], now)
            chapter["review_source_id"] = chapter["revision"]
            persist(conn, run, now)
            return dict(chapter, confirmations=[confirmation(*confirm_args)])
        model = (body.get("proposed_changes", {}) if op == "preview_chapter" else body)[
            "model_selection"
        ]
        chapter_args = (run, chapter, actor, "generate", str(version), {"model_selection": model})
        if op == "preview_chapter":
            return confirmation(*chapter_args)
        if op == "generate":
            if protected(chapter):
                verify(chapter_args, body)
            task = self.enqueue(conn, actor, project, run, version, body, now, chapter=chapter)
            persist(conn, run, now)
            return task
        raise AccountError("VALIDATION_BAD_REQUEST", 400)

    def complete_run(self, conn, actor, project, version, run, body, now):
        require_revision(run["revision"], body.get("expected_revision"))
        state = run["data"]
        final = current_final(state)
        if not final or final["id"] != body["final_id"] or final["acceptance"] != "accepted":
            raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
        require_revision(final["revision"], body["final_revision"])
        required, _, _, blockers = confirmed_sources(state)
        sources = {
            item["chapter_id"]: item["revision"] for item in final["source_chapter_revisions"]
        }
        if (
            blockers
            or final["source_outline_revision"] != state["outline"]["confirmed_revision"]
            or any(
                sources.get(item["chapter_id"]) != item["confirmed_revision"] for item in required
            )
            or any(job["status"] in ACTIVE for job in run_jobs(conn, run))
        ):
            raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
        verify_final_references(conn, project["id"], final)
        rendered, problems, occurrences = completed_markdown(
            final, saved_bibliography(state, final)
        )
        if rendered != final["content"]["content"]:
            state.setdefault("final_archive", []).append(copy.deepcopy(final))
            previous_state = final["content"]["content_state"]
            write_content(final, rendered, actor, "Review.Complete", stamp(now))
            final.pop("confirmed_revision")
            final["content"]["content_state"] = previous_state
            final.pop("review_source_id", None)
        final["citation_format"] = "paper_passage"
        final["citation_occurrences"] = occurrences
        if problems:
            diagnostics = review_issues(
                problems, final["knowledge_version_id"], final["revision"], "citation_link"
            )
            final["citation_issues"].extend(diagnostics)
            final["issues"].extend(diagnostics)
        state["completion"] = {
            "final_id": final["id"],
            "final_revision": final["revision"],
            "actor_id": str(actor),
            "at": stamp(now),
        }
        persist(conn, run, now)
        return run_view(conn, run, version)

    def final_operation(self, conn, actor, project, version, run, op, data, now):
        state = run["data"]
        body = data.get("body", {})
        if op in {
            "read_final",
            "review_final",
            "edit_final",
            "resolve_final_issue",
            "preview_final_action",
            "reject_final",
            "generate_components",
        }:
            final = state.get("finals", {}).get(data["final_id"])
            if not final or final["acceptance"] != "accepted":
                raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
            verify_final_references(conn, project["id"], final)
            if op == "read_final":
                return final_view(final)
            require_revision(final["revision"], body.get("expected_revision"))
            if op in {"edit_final", "resolve_final_issue"}:
                if final["id"] != state["current_final_id"]:
                    raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
                if op == "edit_final":
                    self.edit_final(conn, project, state, final, actor, now, body["markdown"])
                else:
                    self.resolve_final_issue(final, actor, now, data["issue_id"], body)
                persist(conn, run, now)
                return final_view(final)
            if op == "reject_final" or (
                op == "preview_final_action" and body["action"] == "reject"
            ):
                args = (
                    run,
                    final,
                    actor,
                    "reject",
                    final["knowledge_version_id"],
                    {
                        "components": ["body", "abstract", "references"],
                        "authority_epoch": str(project["authority_epoch"]),
                    },
                )
                if op == "preview_final_action":
                    return confirmation(*args)
                verify(args, body)
                final.update(
                    acceptance="rejected",
                    acceptance_source="explicit_rejection",
                    rejected_at=stamp(now),
                    rejected_by=str(actor),
                    revision=str(uuid4()),
                )
                if state.get("current_final_id") == final["id"]:
                    state["current_final_id"] = None
                persist(conn, run, now)
                return {"id": final["id"], "revision": final["revision"], "acceptance": "rejected"}
            deps = final["input_dependencies"]
            if final["content"].get("source_action") == "Review.EditFinal" and (
                final.get("review_source_id") != final["revision"]
                or deps.get("source_revisions", {}).get(final["revision"]) != final["revision"]
            ):
                raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
            if not dependency_allowed(deps, load(conn, project), actor, project):
                raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
            context = {"final_id": final["id"], "final_revision": final["revision"]}
            if op in {"preview_final_action", "generate_components"}:
                if final["id"] != state["current_final_id"]:
                    raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
                params = body.get("proposed_changes", body)
                selection = sorted(params["components"])
                args = (
                    run,
                    final,
                    actor,
                    "generate_components",
                    str(version),
                    {
                        "components": selection,
                        "model_selection": params["model_selection"],
                        "authority_epoch": str(project["authority_epoch"]),
                    },
                )
                if op == "preview_final_action":
                    return confirmation(*args)
                if protected(final) or body.get("confirmation_token"):
                    verify(args, body)
                context["components"] = selection
        else:
            preview, deps = self.final_preview(conn, actor, project, run)
            existing = current_final(state)
            selection = (
                data.get("model_selection")
                if op == "finalization_preview"
                else body["model_selection"]
            )
            args = None
            if existing and protected(existing) and selection is not None:
                args = (
                    run,
                    existing,
                    actor,
                    "finalize",
                    str(version),
                    {
                        "components": ["body", "abstract", "references"],
                        "model_selection": selection,
                        "source_revisions": preview["source_revisions"],
                        "authority_epoch": str(project["authority_epoch"]),
                    },
                )
                preview["blocked_reasons"].remove("FINAL_CONTENT_PROTECTED")
            if op == "finalization_preview":
                if args and not preview["blocked_reasons"]:
                    self.terms.project(conn, actor, project["id"], True)
                    self.terms.model(conn, actor, selection)
                    preview["confirmations"] = [confirmation(*args)]
                return preview
            require_revision(preview["revision"], body.get("expected_revision"))
            if preview["source_revisions"] != body["source_revisions"]:
                raise AccountError("STATE_REVISION_CONFLICT", 412)
            if preview["blocked_reasons"]:
                raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
            if args:
                verify(args, body)
            elif body.get("confirmation_token"):
                raise AccountError("STATE_CONFIRMATION_STALE", 409)
            context = {
                "final_id": str(uuid4()),
                "source_revisions": preview["source_revisions"],
                "previous_final_revision": preview["revision"],
                "previous_final_id": state.get("current_final_id"),
            }
        result = self.enqueue(
            conn,
            actor,
            project,
            run,
            version,
            body,
            now,
            review_deps=deps,
            final_context=context,
        )
        persist(conn, run, now)
        return result

    def edit_final(self, conn, project, state, final, actor, now, markdown):
        state.setdefault("final_archive", []).append(copy.deepcopy(final))
        write_content(final, markdown, actor, "Review.EditFinal", stamp(now))
        final.pop("confirmed_revision")
        final.pop("abstract", None)
        final.pop("keywords", None)
        final["original_bibliography"] = saved_bibliography(state, final)
        final["citation_issues"] = review_issues(
            final_citation_advice(
                markdown,
                final["references"],
                final["original_bibliography"],
                paper_passages=final.get("citation_format") == "paper_passage",
            ),
            final["knowledge_version_id"],
            final["revision"],
            "citation_link",
        )
        final["issues"] = list(final["citation_issues"])
        # The edited text is a new input for any future model review.
        refs = dict(final["input_dependencies"]["source_revisions"])
        refs.pop(final.get("review_source_id"), None)
        identity = final["revision"]
        source(conn, project, identity, now)
        refs[identity] = identity
        final["review_source_id"] = identity
        final["input_dependencies"] = {"source_ids": sorted(refs), "source_revisions": refs}

    def resolve_final_issue(self, final, actor, now, identity, body):
        groups = [final["citation_issues"], *(entry["issues"] for entry in final["review_history"])]
        issue = next((item for group in groups for item in group if item["id"] == identity), None)
        if issue is None:
            raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
        require_revision(issue["revision"], body["issue_revision"])
        if issue["resolution"] != "open":
            raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
        issue.update(
            revision=str(uuid4()),
            resolution="ignored" if body["action"] == "ignore" else "handled",
            actor_id=str(actor),
            resolved_at=stamp(now),
            note=body["note"],
        )
        final["issues"] = [issue if item["id"] == identity else item for item in final["issues"]]

    def final_preview(self, conn, actor, project, run):
        state = run["data"]
        required, optional, chapters, blockers = confirmed_sources(state)
        materials = load(conn, project)
        refs = dict(state.get("outline_dependencies", {}).get("source_revisions", {}))
        selected = []
        for chapter in chapters:
            try:
                verify_chapter_references(conn, project["id"], chapter)
                part = review_dependencies(state, chapter)["source_revisions"]
                if any(refs[k] != part[k] for k in refs.keys() & part.keys()):
                    raise ValueError("Conflicting source revisions")
                candidate = refs | part
                deps = {"source_ids": sorted(candidate), "source_revisions": candidate}
                if not dependency_allowed(deps, materials, actor, project):
                    raise ValueError("Restricted review inputs")
            except AccountError, ValueError:
                if chapter["required"]:
                    blockers.append("CHAPTER_SOURCE_RESTRICTED")
                    selected.append(chapter)
                continue
            refs = candidate
            selected.append(chapter)
        sources = source_revisions(state["outline"], selected)
        if any(j["status"] in ACTIVE for j in run_jobs(conn, run)):
            blockers.append("REVIEW_TASK_ACTIVE")
        if project["status"] != "active":
            blockers.append("PROJECT_READ_ONLY")
        if state.get("completion"):
            blockers.append("REVIEW_RUN_COMPLETED")
        existing = current_final(state)
        if existing and protected(existing):
            blockers.append("FINAL_CONTENT_PROTECTED")
        return {
            "revision": preview_revision(state, sources),
            "required_chapters": required,
            "optional_chapters": optional,
            "source_revisions": sources,
            "confirmations": [],
            "blocked_reasons": sorted(set(blockers)),
        }, {"source_ids": sorted(refs), "source_revisions": refs}

    def enqueue(
        self,
        conn: sa.Connection,
        actor: UUID,
        project: Mapping[str, Any],
        run: dict[str, Any],
        version: UUID,
        body: dict[str, Any],
        now: datetime,
        *,
        chapter: dict[str, Any] | None = None,
        initial: bool = False,
        review_deps: dict[str, Any] | None = None,
        final_context: dict[str, Any] | None = None,
        outline_replacement: str | None = None,
    ) -> dict[str, Any]:
        cid = UUID(chapter["id"]) if chapter else None
        if conn.scalar(
            sa.select(tasks.c.id).where(
                tasks.c.run_id == run["id"], tasks.c.chapter_id == cid, tasks.c.status.in_(ACTIVE)
            )
        ):
            raise AccountError("LOCK_CONTENT_BUSY", 409)
        _, config = self.terms.model(conn, actor, body["model_selection"])
        revision = uuid4()
        state = run["data"]
        sid = state["brief_source_id"]
        deps = review_deps or {"source_ids": [sid], "source_revisions": {sid: sid}}
        if chapter:
            deps = outline_input_dependencies(
                state, load(conn, project), actor, project, review_deps
            )
        row = dict(
            id=uuid4(),
            attempt_id=uuid4(),
            project_id=project["id"],
            owner_id=actor,
            run_id=run["id"],
            chapter_id=cid,
            knowledge_version_id=version,
            operation=(
                "final_components"
                if "components" in final_context
                else "final_review"
                if "final_revision" in final_context
                else "finalize"
            )
            if final_context is not None
            else "outline_review"
            if review_deps is not None and chapter is None
            else "chapter_review"
            if review_deps is not None
            else "chapter"
            if chapter
            else "outline",
            status="queued",
            created_at=now,
            data={
                "initial": initial,
                "revision": str(revision),
                "authority_epoch": project["authority_epoch"],
                "config": config["data"],
                "config_revision": str(config["revision"]),
                "model_selection": body["model_selection"],
                "input_dependencies": deps,
                "submission_source_ids": [sid] if initial else [],
                "outline_revision": state["outline"]["revision"] if state["outline"] else None,
                "chapter_revision": chapter["revision"] if chapter else None,
                "overwrite_revision": chapter["revision"]
                if review_deps is None and chapter and protected(chapter)
                else None,
                "approved_by": str(actor)
                if review_deps is None and chapter and protected(chapter)
                else None,
                "events": [event_record("queued", revision, now)],
                **(final_context or {}),
                **({"outline_replacement": outline_replacement} if outline_replacement else {}),
                **(
                    {
                        "review_access": review_access_snapshot(
                            load(conn, project), actor, project, deps["source_ids"]
                        )
                    }
                    if chapter or review_deps is not None or outline_replacement
                    else {}
                ),
            },
        )
        conn.execute(tasks.insert().values(**row))
        return task_view(row)


def cancel_project_reviews(conn, project_id):
    """Caller holds the Project row lock for the governance transition."""
    active = (
        conn.execute(
            sa.select(tasks).where(tasks.c.project_id == project_id, tasks.c.status.in_(ACTIVE))
        )
        .mappings()
        .all()
    )
    now = datetime.now(UTC)
    for task in active:
        update_task(conn, task, "cancelled", now)
    for run_id in {task["run_id"] for task in active}:
        persist(conn, row_for(conn, runs, runs.c.id == run_id), now)
