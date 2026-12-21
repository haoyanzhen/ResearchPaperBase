"""Research-owned atomic acceptance and reads under the shared Project lock."""

import os
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import sqlalchemy as sa

from rpb.adapters.knowledge_baseline_papers import content_digest
from rpb.adapters.knowledge_read import latest_published
from rpb.adapters.llm import event_record, require_revision
from rpb.adapters.research_confirmation import previews, verify
from rpb.adapters.research_dispatch import close_unknown, policy
from rpb.adapters.research_tables import catalogs, sessions
from rpb.adapters.research_turn_tables import receipts, turns
from rpb.adapters.runs import page
from rpb.modules.account_config.application.ports import AccountError

ACTIVE = ("queued", "running", "waiting_user")


# Only previously accepted turns may still use the retired guided path.
NEW_CONSTRAINTS = ("free", "strict")


def stamp(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


def attempt_url(row: Any) -> str:
    return (
        f"/api/v1/projects/{row['project_id']}/research-sessions/"
        f"{row['session_id']}/attempts/{row['attempt_id']}"
    )


def task_view(row: Any) -> dict[str, Any]:
    payload = row["payload"]
    base = f"/api/v1/tasks/{row['task_id']}"
    return {
        "task_id": str(row["task_id"]),
        "attempt_id": payload["execution_attempt_id"],
        "operation_id": "Research.SendMessage",
        "target": {"type": "research_response_attempt", "id": str(row["attempt_id"])},
        "project_id": str(row["project_id"]),
        "knowledge_version_id": str(row["knowledge_version_id"]),
        "execution_status": row["status"],
        "status_url": base,
        "events_url": base + "/events",
        "cancel_url": attempt_url(row) + "/cancel" if row["status"] in ACTIVE else None,
        "result_refs": [
            {
                "type": "research_response_attempt",
                "id": str(row["attempt_id"]),
                "url": attempt_url(row),
            }
        ]
        if row["status"] == "succeeded"
        else [],
        "revision": payload["revision"],
        "created_at": stamp(row["created_at"]),
        "updated_at": payload["updated_at"],
        "started_at": payload.get("started_at"),
        "finished_at": payload.get("finished_at"),
        "stage": payload.get("stage", "retrieval"),
        "business_state": {
            "target_type": "research_response_attempt",
            "target_id": str(row["attempt_id"]),
            "state": row["status"],
            "revision": payload["revision"],
        },
        "waiting_items": [
            {
                "kind": "research_empty",
                "subject": {"type": "research_response_attempt", "id": str(row["attempt_id"])},
                "subject_revision": payload["revision"],
                "owner": {"type": "research_session", "id": str(row["session_id"])},
                "read_url": attempt_url(row),
                "allowed_actions": ["continue_without_evidence"],
            }
        ]
        if row["status"] == "waiting_user" and payload.get("retrieval_status") == "empty"
        else [],
        "cancel_requested_at": payload.get("cancel_requested_at"),
        "error": payload.get("error"),
        "warnings": payload.get("warnings", []),
        "event_cursor": payload["events"][-1]["cursor"],
        "partial_result_ref": {
            "type": "task_output",
            "id": str(row["task_id"]),
            "url": base + "/output",
        }
        if "partial_text" in payload
        else None,
        "target_location": {
            "parent_type": "research_session",
            "parent_id": str(row["session_id"]),
            "read_url": attempt_url(row),
        },
        "material_use_notices": payload.get("material_use_notices", []),
    }


def research_report(row: Any) -> dict[str, Any]:
    """Only expose fixed categories and bounded, reviewed counts from accepted E turns."""
    data = row["payload"]
    if (
        row["status"] != "succeeded"
        or data.get("research_strategy") != "E"
        or not data.get("accepted_text")
        or data.get("no_evidence")
    ):
        return {}
    trace = data.get("retrieval_trace", {})
    summary = trace.get("agent_summary", {})
    stop = summary.get("stop")
    if stop not in ("stop", "limit", "duplicate"):
        return {}
    counts = {
        "searches": trace.get("followup_searches"),
        "questions": summary.get("questions"),
        "unresolved": summary.get("unresolved"),
    }
    if not all(type(n) is int for n in counts.values()) or not (
        0 <= counts["searches"] <= 2
        and 1 <= counts["questions"] <= 8
        and 0 <= counts["unresolved"] <= counts["questions"]
    ):
        return {}
    return {"research_report": {**counts, "stop": stop}}


def retrieval_sources(row: Any) -> dict[str, list[str]]:
    """Show only the kinds of context packed for a successful reply."""
    data = row["payload"]
    items = data.get("evidence_items")
    if (
        row["status"] != "succeeded"
        or not data.get("accepted_text")
        or data.get("no_evidence")
        or not isinstance(items, list)
    ):
        return {}
    found: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        channels = item.get("channels")
        if isinstance(channels, list):
            found.update(key for key in ("vector", "lexical") if key in channels)
        paths = item.get("graph_paths")
        if isinstance(paths, list) and any(isinstance(path, dict) and path for path in paths):
            found.add("graph")
    ordered = [key for key in ("vector", "lexical", "graph") if key in found]
    return {"retrieval_sources": ordered} if ordered else {}


def attempt_view(row: Any) -> dict[str, Any]:
    data = row["payload"]
    return {
        "id": str(row["attempt_id"]),
        "revision": data["revision"],
        "status": row["status"],
        "partial_result_ref": f"/api/v1/tasks/{row['task_id']}/output"
        if "partial_text" in data
        else None,
        **research_report(row),
        **retrieval_sources(row),
        **({"agent_constraint": data["agent_constraint"]} if "agent_constraint" in data else {}),
        "accepted_text": data.get("accepted_text"),
        "evidence": data.get("evidence", []),
        "retrieval_status": data.get("retrieval_status", "pending"),
        "no_evidence": data.get("no_evidence", False),
        "error": data.get("error"),
        "task": task_view(row),
        "confirmations": previews(row),
    }


def turn_view(row: Any) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "session_id": str(row["session_id"]),
        "knowledge_version_id": str(row["knowledge_version_id"]),
        "user_message": {
            "id": str(row["user_message_id"]),
            "text": row["text"],
            "created_at": stamp(row["created_at"]),
        },
        "attempts": [attempt_view(row)],
    }


def history_ids(conn: Any, session_id: UUID) -> list[str]:
    # Admission freezes identities only. Policy must be checked before the worker
    # reads historical text; do not load private history merely to build this list.
    rows = conn.execute(
        sa.select(
            turns.c.user_message_id,
            turns.c.attempt_id,
            turns.c.status,
            turns.c.payload["accepted_text"].astext.is_not(None).label("has_reply"),
        )
        .where(turns.c.session_id == session_id)
        .order_by(turns.c.turn_order)
    ).mappings()
    result = []
    for row in rows:
        result.append(str(row["user_message_id"]))
        if row["status"] == "succeeded" and row["has_reply"]:
            result.append(str(row["attempt_id"]))
    return result


def advisory_enabled(strategy: object) -> bool:
    return strategy == "E" and os.getenv("RPB_RESEARCH_DELIVERY") == "advisory"


def invoke(
    store: Any,
    conn: Any,
    actor: UUID,
    project: Any,
    operation: str,
    data: dict[str, Any],
    key: str | None,
) -> Any:
    session_id = UUID(data["session_id"])
    session = (
        conn.execute(
            sa.select(sessions)
            .where(sessions.c.id == session_id, sessions.c.project_id == project["id"])
            .with_for_update()
        )
        .mappings()
        .first()
    )
    if session is None:
        raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
    scope = sa.and_(turns.c.project_id == project["id"], turns.c.session_id == session_id)
    if operation == "turns":
        rows = conn.execute(
            sa.select(turns).where(scope).order_by(turns.c.created_at, turns.c.id)
        ).mappings()
        secret = conn.scalar(
            sa.select(catalogs.c.cursor_secret).where(catalogs.c.project_id == project["id"])
        )
        result = page(
            [turn_view(row) for row in rows],
            data,
            secret,
            [str(actor), str(project["id"]), str(session_id), "turns"],
        )
        try:
            if advisory_enabled(policy()["research_strategy"]):
                result["agent_constraint_available"] = True
        except AccountError:
            # Misconfiguration must not block reading history.
            pass
        return result
    row = None
    if operation in {"attempt", "cancel_response", "continue_without_evidence"}:
        row = (
            conn.execute(
                sa.select(turns).where(scope, turns.c.attempt_id == UUID(data["attempt_id"]))
            )
            .mappings()
            .first()
        )
        if row is None:
            raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
        if operation == "attempt":
            return attempt_view(row)
    if operation not in {"send_message", "cancel_response", "continue_without_evidence"}:
        raise AccountError("VALIDATION_BAD_REQUEST", 400)
    if not key or not 16 <= len(key) <= 128 or any(not 32 <= ord(c) <= 126 for c in key):
        raise AccountError("VALIDATION_BAD_REQUEST", 400)
    body = data["body"]
    fingerprint = content_digest({"body": body, "attempt_id": data.get("attempt_id")})
    receipt_scope = sa.and_(
        receipts.c.project_id == project["id"],
        receipts.c.actor_id == actor,
        receipts.c.session_id == session_id,
        receipts.c.operation == operation,
        receipts.c.key == key,
    )
    old = conn.execute(sa.select(receipts).where(receipt_scope)).mappings().first()
    now = datetime.now(UTC)
    if old:
        state = conn.scalar(sa.select(turns.c.status).where(turns.c.id == old["turn_id"]))
        if old["expires_at"] > now or state in ACTIVE:
            if old["fingerprint"] != fingerprint:
                raise AccountError("STATE_IDEMPOTENCY_CONFLICT", 409)
            return old["result"]
        conn.execute(receipts.delete().where(receipt_scope))
    if session["status"] != "active":
        raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
    if operation == "send_message":
        # Match old receipts first, including retries from pre-upgrade clients.
        if body.get("agent_constraint", "free") not in NEW_CONSTRAINTS:
            raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
        require_revision(session["revision"], body.get("expected_revision"))
        if conn.scalar(sa.select(turns.c.id).where(scope, turns.c.status.in_(ACTIVE))):
            raise AccountError("LOCK_CONTENT_BUSY", 409)
        version = latest_published(conn, project["id"])
        _, config = store.terms.model(conn, actor, body["model_selection"])
        messages = history_ids(conn, session_id)
        order = (conn.scalar(sa.select(sa.func.max(turns.c.turn_order)).where(scope)) or 0) + 1
        revision = uuid4()
        row = dict(
            id=uuid4(),
            project_id=project["id"],
            session_id=session_id,
            turn_order=order,
            knowledge_version_id=version["id"],
            owner_id=actor,
            user_message_id=uuid4(),
            text=body["text"],
            created_at=now,
            attempt_id=uuid4(),
            task_id=uuid4(),
            status="queued",
            payload={
                "revision": str(revision),
                "updated_at": stamp(now),
                **policy(),
                "execution_attempt_id": str(uuid4()),
                "authority_epoch": project["authority_epoch"],
                "model_selection": body["model_selection"],
                "config_revision": str(config["revision"]),
                "config": config["data"],
                "history_message_ids": messages,
                "events": [event_record("queued", revision, now)],
            },
        )
        if advisory_enabled(row["payload"]["research_strategy"]):
            row["payload"]["delivery_mode"] = "advisory"
            row["payload"]["agent_constraint"] = body.get("agent_constraint", "free")
        elif "agent_constraint" in body:
            raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
        conn.execute(turns.insert().values(**row))
        from rpb.adapters.research_inputs import register_question

        register_question(conn, project, row)
        conn.execute(
            sessions.update()
            .where(sessions.c.id == session_id)
            .values(revision=uuid4(), updated_at=now)
        )
        value = {
            "turn": turn_view(row),
            "attempt_id": str(row["attempt_id"]),
            "task": task_view(row),
        }
    elif operation == "continue_without_evidence":
        assert row is not None
        require_revision(row["payload"]["revision"], body.get("expected_revision"))
        verify(row, body)
        row = dict(row)
        revision = uuid4()
        row["status"] = "queued"
        row["payload"] = {
            **row["payload"],
            "revision": str(revision),
            "updated_at": stamp(now),
            "continue_without_evidence": True,
            "no_evidence": True,
            "events": [*row["payload"]["events"], event_record("queued", revision, now)],
        }
        conn.execute(
            turns.update()
            .where(turns.c.id == row["id"])
            .values(status="queued", payload=row["payload"])
        )
        conn.execute(
            sessions.update()
            .where(sessions.c.id == session_id)
            .values(revision=uuid4(), updated_at=now)
        )
        value = task_view(row)
    else:
        assert row is not None
        require_revision(row["payload"]["revision"], body.get("expected_revision"))
        if row["status"] not in (*ACTIVE, "cancelled"):
            raise AccountError("STATE_NOT_CANCELLABLE", 409)
        if row["status"] in ACTIVE:
            row = cancel_turn(conn, row, now)
        value = {"task": task_view(row)}
    expires = now + timedelta(hours=48)
    result = {
        "value": value,
        "expires_at": stamp(expires),
        "original_request_id": data["request_id"],
    }
    conn.execute(
        receipts.insert().values(
            project_id=project["id"],
            actor_id=actor,
            session_id=session_id,
            operation=operation,
            key=key,
            fingerprint=fingerprint,
            turn_id=row["id"],
            expires_at=expires,
            result=result,
        )
    )
    return result


def cancel_turn(conn: Any, row: Any, now: datetime, *, governance: bool = False) -> dict[str, Any]:
    """Caller holds the authorized Project lock; revoke before releasing the slot."""
    close_unknown(row["payload"])
    updated = dict(row)
    payload = dict(updated["payload"])
    revision = uuid4()
    payload.update(
        revision=str(revision),
        updated_at=stamp(now),
        finished_at=stamp(now),
        cancel_requested_at=stamp(now),
    )
    payload["events"] = [*payload["events"], event_record("cancelled", revision, now)]
    if governance:
        payload["warnings"] = [
            {"code": "execution_authority_revoked", "message": "项目或账号状态变化，回复已取消。"}
        ]
    updated.update(status="cancelled", payload=payload)
    conn.execute(
        turns.update()
        .where(turns.c.id == updated["id"])
        .values(status="cancelled", payload=payload)
    )
    conn.execute(
        sessions.update()
        .where(sessions.c.id == updated["session_id"])
        .values(revision=uuid4(), updated_at=now)
    )
    return updated


def cancel_project_research(conn: Any, project_id: UUID) -> None:
    """Governance transaction already holds the Project lock, including ABA changes."""
    rows = (
        conn.execute(
            sa.select(turns).where(turns.c.project_id == project_id, turns.c.status.in_(ACTIVE))
        )
        .mappings()
        .all()
    )
    now = datetime.now(UTC)
    for row in rows:
        cancel_turn(conn, row, now, governance=True)
