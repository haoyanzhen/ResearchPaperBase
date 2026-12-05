"""Research session persistence through the current account and Project boundaries."""

import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import sqlalchemy as sa

from rpb.adapters import research_turns
from rpb.adapters.knowledge_baseline_papers import content_digest
from rpb.adapters.knowledge_read import latest_published
from rpb.adapters.research_tables import catalogs, commands, sessions
from rpb.adapters.research_turn_tables import turns
from rpb.adapters.runs import page
from rpb.modules.account_config.application.ports import AccountError


class ResearchStore:
    def __init__(self, terms: Any) -> None:
        self.terms, self.account = terms, terms.account
        self.files = None

    @staticmethod
    def view(row: Any, version: Any, conn: Any = None) -> dict[str, Any]:
        latest = None
        if conn is not None:
            latest = (
                conn.execute(
                    sa.select(turns)
                    .where(turns.c.session_id == row["id"])
                    .order_by(turns.c.turn_order.desc())
                    .limit(1)
                )
                .mappings()
                .first()
            )
        return {
            **{k: str(row[k]) for k in ("id", "project_id", "revision")},
            "title": row["title"],
            "status": row["status"],
            "created_at": row["created_at"].isoformat().replace("+00:00", "Z"),
            "updated_at": row["updated_at"].isoformat().replace("+00:00", "Z"),
            "latest_knowledge_version_id": str(version["id"]),
            "last_execution_knowledge_version_id": str(latest["knowledge_version_id"])
            if latest
            else None,
            "current_attempt_id": str(latest["attempt_id"])
            if latest and latest["status"] in research_turns.ACTIVE
            else None,
            "available_actions": [],
            "no_project_evidence": not bool(
                version["manifest"].get("papers") or version["manifest"].get("materials")
            ),
        }

    def invoke(
        self,
        operation: str,
        token: str,
        csrf: str | None,
        target: str | None,
        data: dict[str, Any],
        key: str | None,
        expected_actor: str | None = None,
    ) -> Any:
        with self.account.authorized_connection(token, csrf) as (conn, actor):
            if expected_actor is not None and expected_actor != str(actor):
                raise AccountError("AUTH_SESSION_INVALID", 401)
            if operation in {"task", "events", "output"}:
                row = (
                    conn.execute(sa.select(turns).where(turns.c.task_id == UUID(str(target))))
                    .mappings()
                    .first()
                )
                if row is None:
                    raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
                self.terms.project(conn, actor, row["project_id"])
                # Re-read after authorization/Project lock to obtain one committed snapshot.
                row = conn.execute(sa.select(turns).where(turns.c.id == row["id"])).mappings().one()
                view = research_turns.task_view(row)
                if operation == "output":
                    payload = row["payload"]
                    if "partial_text" not in payload:
                        raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
                    text = payload["partial_text"]
                    return {
                        "task_id": str(row["task_id"]),
                        "attempt_id": payload["execution_attempt_id"],
                        "output_revision": payload["revision"],
                        "text": text,
                        "text_length_chars": len(text),
                        "execution_status": row["status"],
                        "event_cursor": view["event_cursor"],
                        "citations": payload.get("evidence", []),
                        "warnings": view["warnings"],
                        "result_refs": view["result_refs"],
                        "business_state": view["business_state"],
                        "material_use_notices": view["material_use_notices"],
                    }
                return (
                    {"view": view, "events": row["payload"]["events"]}
                    if operation == "events"
                    else view
                )
            project = self.terms.project(
                conn,
                actor,
                UUID(str(target)),
                operation
                in {"create", "send_message", "cancel_response", "continue_without_evidence"},
            )
            if operation in {
                "turns",
                "attempt",
                "send_message",
                "cancel_response",
                "continue_without_evidence",
            }:
                return research_turns.invoke(self, conn, actor, project, operation, data, key)
            if operation in {"resolve_evidence", "read_published_paper", "read_published_material"}:
                from rpb.adapters.knowledge_evidence import material, paper, resolve

                version_id = data.get("version_id") or latest_published(conn, project["id"])["id"]
                if operation == "resolve_evidence":
                    return resolve(conn, self.files, project["id"], version_id, data["evidence_id"])
                if operation == "read_published_material":
                    from rpb.adapters.txt_supplements import candidate_sources

                    result = material(conn, project["id"], version_id, data["asset_id"])
                    sources = conn.execute(
                        sa.select(
                            candidate_sources.c.supplement_id,
                            candidate_sources.c.input_revision,
                            candidate_sources.c.document_asset_id,
                        )
                        .where(
                            candidate_sources.c.project_id == project["id"],
                            candidate_sources.c.asset_id == data["asset_id"],
                        )
                        .order_by(candidate_sources.c.supplement_id)
                    ).mappings()
                    result["candidate_sources"] = [
                        {k: str(v) for k, v in source.items()} for source in sources
                    ]
                    return result
                return paper(conn, project["id"], version_id, data["asset_id"])
            if operation == "read_published_graph":
                from rpb.adapters.knowledge_graph_read import graph_page

                version_id = data.get("version_id") or latest_published(conn, project["id"])["id"]
                from rpb.adapters.search_terms import load

                secret = load(conn, project)["cursor_secret"]
                return graph_page(conn, self.files, project["id"], version_id, actor, secret, data)
            if operation in {"published_file_access", "published_file_download"}:
                from rpb.adapters.knowledge_files import read_file

                meta, content = read_file(
                    conn,
                    self.files,
                    project["id"],
                    data["version_id"],
                    data["document_id"],
                    data.get("asset_id"),
                    data.get("asset_kind"),
                )
                return meta if operation == "published_file_access" else (meta, content)
            # The shared Project lock serializes this resolution with publication.
            version = latest_published(conn, project["id"])
            if operation == "read":
                row = (
                    conn.execute(
                        sa.select(sessions).where(
                            sessions.c.project_id == project["id"],
                            sessions.c.id == UUID(data["session_id"]),
                        )
                    )
                    .mappings()
                    .first()
                )
                if row is None:
                    raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
                return self.view(row, version, conn)
            secret = conn.scalar(
                sa.select(catalogs.c.cursor_secret).where(catalogs.c.project_id == project["id"])
            )
            if operation == "list":
                rows = conn.execute(
                    sa.select(sessions)
                    .where(sessions.c.project_id == project["id"])
                    .order_by(sessions.c.created_at.desc(), sessions.c.id.desc())
                ).mappings()
                return page(
                    [self.view(row, version, conn) for row in rows],
                    data,
                    secret or "empty-catalog",
                    [str(actor), str(project["id"]), "research-sessions"],
                )
            if operation != "create":
                raise AccountError("VALIDATION_BAD_REQUEST", 400)
            if not key or not 16 <= len(key) <= 128 or any(not 32 <= ord(c) <= 126 for c in key):
                raise AccountError("VALIDATION_BAD_REQUEST", 400)
            timestamp = datetime.now(UTC)
            fingerprint = content_digest(data["body"])
            condition = sa.and_(
                commands.c.project_id == project["id"],
                commands.c.actor_id == actor,
                commands.c.key == key,
            )
            old = conn.execute(sa.select(commands).where(condition)).mappings().first()
            if old and old["expires_at"] > timestamp:
                if old["fingerprint"] != fingerprint:
                    raise AccountError("STATE_IDEMPOTENCY_CONFLICT", 409)
                return old["result"]
            if old:
                conn.execute(commands.delete().where(condition))
            row = dict(
                id=uuid4(),
                project_id=project["id"],
                revision=uuid4(),
                title=data["body"].get("title") or "新研究会话",
                status="active",
                created_at=timestamp,
                updated_at=timestamp,
            )
            if secret is None:
                conn.execute(
                    catalogs.insert().values(
                        project_id=project["id"], cursor_secret=secrets.token_hex(32)
                    )
                )
            conn.execute(sessions.insert().values(**row))
            expires = timestamp + timedelta(hours=24)
            result = {
                "value": self.view(row, version),
                "expires_at": expires.isoformat().replace("+00:00", "Z"),
                "original_request_id": data["request_id"],
            }
            conn.execute(
                commands.insert().values(
                    project_id=project["id"],
                    actor_id=actor,
                    key=key,
                    fingerprint=fingerprint,
                    result=result,
                    expires_at=expires,
                )
            )
            return result
