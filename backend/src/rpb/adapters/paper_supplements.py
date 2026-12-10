"""Preparation and confirmation rules for Project-scoped paper supplements."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import sqlalchemy as sa

from rpb.adapters.account import accounts
from rpb.adapters.auth import ACCOUNT_GOVERNANCE_LOCK
from rpb.adapters.llm import event_record, public_error
from rpb.adapters.llm_provider import ProviderFailure
from rpb.adapters.paper_supplement_metadata import (
    PAPER_FIELDS,
    PaperSupplementMetadata,
    file_metadata,
    metadata,
    web_url,
)
from rpb.adapters.project import projects
from rpb.adapters.txt_supplements import uploads
from rpb.modules.account_config.application.ports import AccountError
from rpb.modules.construction.domain.paper_identity import normalized_paper_title
from rpb.modules.construction.domain.runs import RunInputError


def ready(item: Any) -> bool:
    return (
        item["resolution_status"] == "resolved"
        and item["confirmation_status"] == "unconfirmed"
        and item["inclusion_status"] == "pending"
        and item["error"] is None
        and has_title(item["title"])
    )


def has_title(title: Any) -> bool:
    try:
        return bool(normalized_paper_title(title))
    except RunInputError:
        return False


def correct(item: Any, body: Any) -> None:
    if (
        set(body) - {"expected_revision", "title", "metadata", "selected_candidate_id"}
        or len(body) == 1
    ):
        raise AccountError("VALIDATION_FIELD_INVALID", 422)
    if item["resolution_status"] == "ambiguous" and "selected_candidate_id" not in body:
        raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
    if item["error"] is not None:
        raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
    draft = item["metadata"]
    if "selected_candidate_id" in body:
        candidate = next(
            (c for c in item["metadata_candidates"] if c["id"] == body["selected_candidate_id"]),
            None,
        )
        if candidate is None:
            raise AccountError("VALIDATION_FIELD_INVALID", 422)
        item["selected_candidate_id"] = candidate["id"]
        item["source"] = draft_source(candidate, item["source"])
        draft = candidate["metadata"]
    patch = body.get("metadata", {})
    if not isinstance(patch, dict) or set(patch) - set(PAPER_FIELDS):
        raise AccountError("VALIDATION_FIELD_INVALID", 422)
    patch = {**patch, **({"title": body["title"]} if "title" in body else {})}
    for key, value in patch.items():
        if key == "authors":
            valid = (
                isinstance(value, list)
                and len(value) <= 100
                and all(
                    isinstance(name, str) and 1 <= len(name.strip()) <= 500 and "\x00" not in name
                    for name in value
                )
            )
        elif key == "year":
            valid = value is None or type(value) is int and 1 <= value <= 9999
        elif value is None:
            valid = True
        else:
            limit = {"abstract": 20000, "url": 8192}.get(key, 500)
            valid = (
                isinstance(value, str)
                and len(value) <= limit
                and "\x00" not in value
                and (key != "url" or web_url(value) is not None)
            )
        if not valid:
            raise AccountError("VALIDATION_FIELD_INVALID", 422)
    draft = metadata({**draft, **patch})
    if not has_title(draft["title"]):
        raise AccountError("VALIDATION_FIELD_INVALID", 422)
    item.update(
        title=draft["title"],
        metadata=draft,
        resolution_status="resolved",
        preparation_notices=[
            n
            for n in item["preparation_notices"]
            if n["reason"] not in {"missing_title", "metadata_conflict"}
        ],
    )


def governance_lock(conn: Any) -> None:
    conn.execute(sa.select(sa.func.pg_advisory_xact_lock(ACCOUNT_GOVERNANCE_LOCK)))


def permitted(conn: Any, row: Any) -> bool:
    return bool(
        conn.scalar(
            sa.select(projects.c.id)
            .join(accounts, projects.c.owner_id == accounts.c.id)
            .where(
                projects.c.id == row["project_id"],
                projects.c.owner_id == row["actor_id"],
                projects.c.status == "active",
                projects.c.authority_epoch == row["authority_epoch"],
                accounts.c.enabled,
            )
        )
    )


def prepare(conn: Any, engine: Any, identity: UUID) -> bool:
    if not conn.scalar(
        sa.select(sa.func.pg_try_advisory_xact_lock(0x52504250, sa.func.hashtext(str(identity))))
    ):
        return False
    row = (
        conn.execute(
            sa.select(uploads).where(
                uploads.c.id == identity,
                uploads.c.task["execution_status"].astext == "queued",
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        return False
    item = row["supplement"]

    @contextmanager
    def authorize() -> Iterator[None]:
        with engine.begin() as dispatch:
            governance_lock(dispatch)
            if not permitted(dispatch, row):
                raise ProviderFailure("PERMISSION_RESOURCE_UNAVAILABLE")
            yield

    stamp = datetime.now(UTC)
    draft, reason = metadata({}), None
    if permitted(conn, row):
        if item["document_refs"]:
            draft, reason = file_metadata(row["content"], row["filename"])
        else:
            source = item["submitted_source"]
            draft = PaperSupplementMetadata().resolve(source["type"], source["value"], authorize)

    governance_lock(conn)
    if not permitted(conn, row):
        item.update(
            resolution_status="failed",
            preparation_notices=[
                {
                    "reason": "execution_revoked",
                    "message": "论文准备已取消，请重新提交补充。",
                }
            ],
        )
        finish(conn, row, "cancelled", stamp)
        return True
    if reason is not None:
        item["resolution_status"] = "failed"
        item["error"] = {**public_error("VALIDATION_FILE_UNREADABLE"), "message": "PDF 无法读取。"}
        item["preparation_notices"] = [
            {
                "reason": reason,
                "message": {
                    "parser_unavailable": "PDF 解析器不可用，请稍后重新上传或改用论文标识。",
                    "encrypted_content": "PDF 已加密，请上传可读取的版本。",
                    "safety_limit": "PDF 超过本地解析限额。",
                }.get(reason, "PDF 损坏或无法读取，请重新上传。"),
            }
        ]
        finish(conn, row, "failed", stamp)
        return True

    alternative = draft.pop("_alternative", None)
    candidates = [draft_candidate(item, draft, alternate=bool(alternative))]
    if alternative:
        candidates.append(draft_candidate(item, alternative, alternate=True))
        item.update(
            metadata_candidates=candidates,
            selected_candidate_id=None,
            metadata=None,
            title=None,
            resolution_status="ambiguous",
            preparation_notices=[
                {
                    "reason": "metadata_conflict",
                    "message": "论文页面与 DOI 登记的标题不一致。请选择对应论文的元数据。",
                }
            ],
        )
    else:
        draft = candidates[0]["metadata"]
        item.update(
            metadata_candidates=candidates,
            selected_candidate_id=candidates[0]["id"],
            source=draft_source(candidates[0], item["source"]),
            metadata=draft,
            title=draft["title"],
            resolution_status="resolved" if draft["title"] else "failed",
            preparation_notices=[]
            if draft["title"]
            else [
                {
                    "reason": "missing_title",
                    "message": "未获得论文标题。请补齐元数据后确认。",
                }
            ],
        )
    finish(conn, row, "succeeded", stamp)
    return True


def draft_source(candidate: Any, fallback: Any) -> Any:
    evidence = candidate["assessment"]["evidence"]
    return evidence[0]["source"] if evidence else fallback


def draft_candidate(item: Any, draft: dict[str, Any], *, alternate: bool) -> dict[str, Any]:
    source = item["source"]
    if evidence_url := draft.pop("_evidence_url", None):
        source = dict(source, url=evidence_url)
    title_override = item["title"] if not alternate else None
    title = title_override or draft["title"]
    draft["title"] = title if has_title(title) else None
    document = next(iter(item["document_refs"]), None)
    return {
        "id": str(uuid4()),
        "metadata": draft,
        "requires_confirmation": True,
        "conflicts": [{"field": "title", "reason": "metadata_conflict"}] if alternate else [],
        "extraction_source": "file" if document else "provider" if draft["title"] else "identifier",
        "assessment": {
            "confidence": None,
            "missing_fields": [key for key in PAPER_FIELDS if not draft[key]],
            "evidence": [
                {
                    "field": key,
                    "source": source,
                    "document_asset_id": document,
                    "file_revision": item["input_revision"] if document else None,
                    "text_revision_id": None,
                    "locator": None,
                }
                for key in PAPER_FIELDS
                if draft[key] and not (key == "title" and title_override)
            ],
        },
    }


def finish(conn: Any, row: Any, status: str, started: datetime) -> None:
    item, task = row["supplement"], row["task"]
    now = datetime.now(UTC)
    revision = uuid4()
    start = event_record("running", uuid4(), started)
    end = event_record(status, revision, now)
    task.update(
        execution_status=status,
        revision=str(revision),
        event_cursor=end["cursor"],
        started_at=started.isoformat(),
        finished_at=now.isoformat(),
        updated_at=now.isoformat(),
        error=item["error"] if status == "failed" else None,
        result_refs=[
            dict(type="supplement", id=item["id"], url=task["target_location"]["read_url"])
        ]
        if status == "succeeded"
        else [],
    )
    item.update(revision=str(uuid4()), updated_at=now.isoformat())
    conn.execute(
        uploads.update()
        .where(uploads.c.id == row["id"])
        .values(
            supplement=item,
            task=task,
            events=[*row["events"], start, end],
        )
    )
