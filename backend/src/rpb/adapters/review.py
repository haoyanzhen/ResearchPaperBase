"""Authenticated Review commands. Project row locks order admission with publication."""

import copy
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import sqlalchemy as sa

from rpb.adapters.knowledge_baseline_papers import content_digest
from rpb.adapters.knowledge_evidence_tables import evidence
from rpb.adapters.knowledge_read import latest_published
from rpb.adapters.llm import event_record, public_error, require_revision
from rpb.adapters.research_turns import stamp
from rpb.adapters.review_execution import ReviewExecution
from rpb.adapters.review_protection import (
    check_edited_markers,
    confirmation,
    protected,
    verify,
    write_content,
)
from rpb.adapters.review_tables import commands, runs, tasks
from rpb.adapters.runs import page
from rpb.adapters.search_terms import load, save
from rpb.modules.account_config.application.ports import AccountError

ACTIVE = ("queued", "running")


def source(conn, project, identity, now):
    state = load(conn, project)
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


def task_view(job):
    data = job["data"]
    ids = {
        k: str(job[k]) for k in ("project_id", "run_id", "id", "attempt_id", "knowledge_version_id")
    }
    run_url = f"/api/v1/projects/{ids['project_id']}/review-runs/{ids['run_id']}"
    target = {
        "type": "review_run" if data["initial"] else "review_" + job["operation"],
        "id": str(job["chapter_id"] or job["run_id"]),
    }
    product = (
        run_url + "/chapters/" + str(job["chapter_id"])
        if job["chapter_id"]
        else run_url + "/outline"
    )
    refs = (
        [{"type": "review_" + job["operation"], "id": target["id"], "url": product}]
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
        else "Review.Generate" + job["operation"].title(),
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
            "read_url": run_url if data["initial"] else product,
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


def row_for(conn, table, condition):
    row = conn.execute(sa.select(table).where(condition)).mappings().first()
    if row is None:
        raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
    return dict(row)


def run_jobs(conn, run):
    return (
        conn.execute(
            sa.select(tasks)
            .where(tasks.c.run_id == run["id"])
            .order_by(tasks.c.created_at, tasks.c.id)
        )
        .mappings()
        .all()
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
        "lifecycle_status": "running"
        if any(j["status"] in ACTIVE for j in jobs)
        else "waiting_user",
        "phase": "chapters" if outline and outline["confirmed_revision"] else "outline",
        "outline": outline,
        "chapter_summaries": [
            {k: c[k] for k in ("id", "revision", "title", "required", "confirmed_revision")}
            for c in data["chapters"].values()
        ],
        "current_final_id": None,
        "tasks": [task_view(j) for j in jobs],
        "available_actions": [],
    }


def verify_chapter_references(conn, project_id, chapter):
    refs = chapter["evidence"]
    if not refs:
        return
    # Registered evidence is immutable and scoped to both Project and published version.
    registered = conn.scalars(
        sa.select(evidence.c.body).where(
            evidence.c.project_id == project_id,
            evidence.c.knowledge_version_id == UUID(chapter["knowledge_version_id"]),
            evidence.c.id.in_([UUID(ref["id"]) for ref in refs]),
        )
    )
    by_id = {ref["id"]: ref for ref in registered}
    if any(by_id.get(ref["id"]) != ref for ref in refs):
        raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)


def persist(conn, run, now):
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
        writable = operation in {
            "create",
            "confirm",
            "confirm_chapter",
            "generate",
            "generate_outline",
            "edit",
            "cancel",
        }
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
            project = self.terms.project(conn, actor, UUID(target), writable)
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
            use_receipt = writable and operation != "edit"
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
                        data.get("task_id", ""),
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
        if op == "generate_outline":
            # First failed/cancelled outline can be submitted against the still-empty Run.
            if outline is not None:
                raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
            require_revision(run["revision"], body.get("expected_revision"))
            task = self.enqueue(conn, actor, project, run, version, body, now)
            persist(conn, run, now)
            return task
        if outline is None:
            raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
        risks = sorted({x for c in outline["chapters"] for x in c["risk_codes"]})
        outline_args = (run, outline, actor, "confirm", outline["knowledge_version_id"], {})
        if op == "outline":
            return dict(
                outline,
                confirmations=[confirmation(*outline_args, risks=risks)]
                if not outline["confirmed_revision"]
                else [],
            )
        if op in {"preview_outline", "confirm"}:
            require_revision(outline["revision"], body.get("expected_revision"))
            if outline["confirmed_revision"]:
                raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
            if op == "preview_outline":
                return confirmation(*outline_args, risks=risks)
            verify(outline_args, body, risks)
            outline.update(confirmed_revision=outline["revision"], content_state="manual_confirm")
            state["confirmation"] = {
                "actor_id": str(actor),
                "revision": outline["revision"],
                "at": stamp(now),
                "knowledge_version_id": outline["knowledge_version_id"],
                "risks": risks,
            }
            persist(conn, run, now)
            return dict(outline, confirmations=[])
        chapter = state["chapters"].get(data["chapter_id"])
        if chapter is None:
            raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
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
            and not busy
        )
        # Only return a chapter or a token when its evidence belongs to this scope.
        if op in {"chapter", "edit", "confirm_chapter"} or (
            op == "preview_chapter" and body["action"] == "confirm"
        ):
            verify_chapter_references(conn, project["id"], chapter)
        if op == "chapter":
            proofs = [confirmation(*confirm_args)] if can_confirm else []
            return dict(chapter, confirmations=proofs)
        if not outline["confirmed_revision"]:
            raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
        require_revision(chapter["revision"], body.get("expected_revision"))
        if busy:
            raise AccountError("LOCK_CONTENT_BUSY", 409)
        if op == "confirm_chapter" or (op == "preview_chapter" and body["action"] == "confirm"):
            if not can_confirm:
                raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
            if op == "preview_chapter":
                return confirmation(*confirm_args)
            verify(confirm_args, body)
            chapter["confirmed_revision"] = chapter["revision"]
            if chapter["content"]["content_state"] == "agent_draft":
                chapter["content"]["content_state"] = "manual_confirm"
            state.setdefault("chapter_confirmations", []).append(
                {
                    "chapter_id": chapter["id"],
                    "revision": chapter["revision"],
                    "knowledge_version_id": chapter["knowledge_version_id"],
                    "actor_id": str(actor),
                    "at": stamp(now),
                }
            )
            persist(conn, run, now)
            return dict(chapter, confirmations=[])
        if op == "edit":
            if chapter["content"] is None:
                raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
            state["archive"].append(copy.deepcopy(chapter))
            write_content(chapter, body["markdown"], actor, "Review.EditChapter", stamp(now))
            check_edited_markers(chapter)
            persist(conn, run, now)
            return dict(chapter, confirmations=[confirmation(*confirm_args)])
        model = (body.get("proposed_changes", {}) if op == "preview_chapter" else body)[
            "model_selection"
        ]
        args = (run, chapter, actor, "generate", str(version), {"model_selection": model})
        if op == "preview_chapter":
            return confirmation(*args)
        if op == "generate":
            if protected(chapter):
                verify(args, body)
            task = self.enqueue(conn, actor, project, run, version, body, now, chapter=chapter)
            persist(conn, run, now)
            return task
        raise AccountError("VALIDATION_BAD_REQUEST", 400)

    def enqueue(
        self, conn, actor, project, run, version, body, now, *, chapter=None, initial=False
    ):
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
        deps = (
            state["outline_dependencies"]
            if chapter
            else {"source_ids": [sid], "source_revisions": {sid: sid}}
        )
        row = dict(
            id=uuid4(),
            attempt_id=uuid4(),
            project_id=project["id"],
            owner_id=actor,
            run_id=run["id"],
            chapter_id=cid,
            knowledge_version_id=version,
            operation="chapter" if chapter else "outline",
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
                if chapter and protected(chapter)
                else None,
                "approved_by": str(actor) if chapter and protected(chapter) else None,
                "events": [event_record("queued", revision, now)],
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
