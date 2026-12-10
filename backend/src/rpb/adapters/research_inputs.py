"""Trusted admission identity and fail-closed historical input assembly."""

from typing import Any
from uuid import uuid4

import sqlalchemy as sa

from rpb.adapters.knowledge_query_scope import dependency_allowed
from rpb.adapters.research_turn_tables import turns
from rpb.adapters.search_terms import load, save
from rpb.modules.account_config.application.ports import AccountError
from rpb.modules.research.domain.history import HistoricalMessage, HistoricalTurn, select_history


def register_question(conn: Any, project: Any, row: Any) -> None:
    state = load(conn, project)
    identity = str(row["user_message_id"])
    if identity in state["sources"]:
        raise ValueError("question source identity already exists")
    state["sources"][identity] = {
        "content": {},  # The immutable message owns its text, not the classification catalog.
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
    state["revision"] = str(uuid4())
    state["updated_at"] = row["created_at"].isoformat().replace("+00:00", "Z")
    save(conn, project, state)


def question_dependency(row: Any) -> dict[str, Any]:
    identity = str(row["user_message_id"])
    return {"source_ids": [identity], "source_revisions": {identity: identity}}


def read_history(conn: Any, project: Any, row: Any, state: Any) -> tuple[Any, dict[str, str]]:
    actor = row["owner_id"]
    references = row["payload"]["history_message_ids"]
    # Inspect only identity and trusted dependency records before reading text.
    prior = list(
        conn.execute(
            sa.select(
                turns.c.id,
                turns.c.user_message_id,
                turns.c.attempt_id,
                turns.c.status,
                turns.c.knowledge_version_id,
                turns.c.turn_order,
                turns.c.payload["input_dependencies"].label("input_dependencies"),
                turns.c.payload["accepted_text"].astext.is_not(None).label("has_reply"),
            )
            .where(
                turns.c.project_id == project["id"],
                turns.c.session_id == row["session_id"],
                turns.c.turn_order < row["turn_order"],
            )
            .order_by(turns.c.turn_order)
        ).mappings()
    )
    expected = []
    sources: dict[str, str] = {}
    for old in prior:
        lineage = question_dependency(old)
        if not dependency_allowed(lineage, state, actor, project):
            raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
        sources.update(lineage["source_revisions"])
        expected.append(str(old["user_message_id"]))
        if old["status"] == "succeeded" and old["has_reply"]:
            lineage = old["input_dependencies"]
            if not dependency_allowed(lineage, state, actor, project):
                raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
            for identity, revision in lineage["source_revisions"].items():
                if identity in sources and sources[identity] != revision:
                    raise ValueError("history source revisions conflict")
                sources[identity] = revision
            expected.append(str(old["attempt_id"]))
    if expected != references:
        raise ValueError("admitted history identities changed")
    text_rows = {
        record["id"]: record
        for record in conn.execute(
            sa.select(
                turns.c.id,
                turns.c.text,
                turns.c.payload["accepted_text"].astext.label("reply"),
            ).where(
                turns.c.project_id == project["id"], turns.c.id.in_([old["id"] for old in prior])
            )
        ).mappings()
    }
    history = []
    for old in prior:
        text = text_rows[old["id"]]
        version = str(old["knowledge_version_id"])
        history.append(
            HistoricalTurn(
                old["turn_order"],
                HistoricalMessage(str(old["user_message_id"]), "user", text["text"], version),
                HistoricalMessage(str(old["attempt_id"]), "assistant", text["reply"], version)
                if str(old["attempt_id"]) in references
                else None,
            )
        )
    return select_history(history), sources
