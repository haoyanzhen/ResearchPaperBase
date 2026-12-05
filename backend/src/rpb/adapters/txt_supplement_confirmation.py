"""Metadata correction and explicit, revision-bound confirmation of a TXT supplement."""

import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import NAMESPACE_URL, uuid4, uuid5

import sqlalchemy as sa

from rpb.adapters.llm import require_revision
from rpb.adapters.txt_supplements import uploads
from rpb.modules.account_config.application.ports import AccountError


def require_consistent_title(conn: Any, project_id: Any, identity: Any, title: str) -> None:
    # The caller holds the project row lock through confirmation and commit.
    from rpb.modules.construction.domain.material_identity import normalized_material_title

    key = normalized_material_title(title)
    if not key:
        return
    current_digest = (
        sa.select(uploads.c.prepared["sha256"].astext)
        .where(uploads.c.project_id == project_id, uploads.c.id == identity)
        .scalar_subquery()
    )
    conflicts = sa.select(uploads.c.supplement["title"].astext).where(
        uploads.c.project_id == project_id,
        uploads.c.id != identity,
        uploads.c.supplement["confirmation_status"].astext == "confirmed",
        uploads.c.prepared["sha256"].astext != current_digest,
    )
    if any(normalized_material_title(other) == key for other in conn.scalars(conflicts)):
        raise AccountError(
            "STATE_OPERATION_NOT_ALLOWED",
            409,
            details={
                "field": "title",
                "reason": "same_title_different_text",
                "message": "项目中已有相同标题的资料，但正文不同。请修改标题后重新确认。",
            },
        )


def eligible(item: Any) -> bool:
    return (
        item["resolution_status"] == "resolved"
        and bool((item["title"] or "").strip())
        and item["content_format"] == "txt"
        and item["confirmation_status"] == "unconfirmed"
        and item["inclusion_status"] == "pending"
    )


def signed(row: Any, actor: Any, project: Any, expires: int) -> str:
    item = row["supplement"]
    basis = [
        "confirm_supplement",
        str(actor),
        str(project["id"]),
        project["authority_epoch"],
        item["id"],
        item["revision"],
        item["input_revision"],
        expires,
    ]
    signature = hmac.new(row["signing_key"].encode(), json.dumps(basis).encode(), "sha256")
    return f"{expires}.{signature.hexdigest()}"


def detail(row: Any, actor: Any, project: Any) -> dict[str, Any]:
    item = dict(row["supplement"], confirmations=[])
    if project["status"] == "active" and eligible(item):
        expires = int(datetime.now(UTC).timestamp()) + 900
        token = signed(row, actor, project, expires)
        item["confirmations"] = [
            dict(
                confirmation_id=str(uuid5(NAMESPACE_URL, token)),
                action="confirm_supplement",
                target=dict(type="supplement", id=item["id"]),
                subject_revision=item["revision"],
                impact_revision=item["revision"],
                knowledge_version_id=None,
                candidate_revision=None,
                risks=[],
                affected_items=[],
                retained_items=[],
                blocked_reasons=[],
                expires_at=datetime.fromtimestamp(expires, UTC).isoformat(),
                confirmation_token=token,
            )
        ]
    return item


def act(
    conn: Any,
    project: Any,
    actor: Any,
    operation: str,
    identity: Any,
    body: Any,
    key: str | None,
    request_id: str,
) -> Any:
    match = (uploads.c.project_id == project["id"], uploads.c.id == identity)
    row = (
        conn.execute(
            sa.select(
                uploads.c.supplement, uploads.c.signing_key, uploads.c.decisions, uploads.c.task
            ).where(*match)
        )
        .mappings()
        .first()
    )
    if row is None:
        raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
    if operation == "read_supplement":
        return detail(row, actor, project)
    item = row["supplement"]
    decisions = row["decisions"]
    if operation == "confirm_supplement":
        if not key or not 16 <= len(key) <= 128 or not all(32 <= ord(c) <= 126 for c in key):
            raise AccountError("VALIDATION_BAD_REQUEST", 400)
        receipt_key = str(actor) + ":" + key
        digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
        receipt = decisions.get(receipt_key)
        if receipt:
            if digest != receipt["fingerprint"]:
                raise AccountError("STATE_IDEMPOTENCY_CONFLICT", 409)
            return receipt["result"]
    require_revision(item["revision"], body.get("expected_revision"))
    if item["inclusion_status"] != "pending" or row["task"]["execution_status"] not in {
        "failed",
        "succeeded",
    }:
        raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
    stamp = datetime.now(UTC).isoformat()
    if operation == "confirm_supplement":
        if (
            set(body) != {"expected_revision", "confirmation_token", "acknowledged_risk_ids"}
            or body["acknowledged_risk_ids"] != []
        ):
            raise AccountError("VALIDATION_FIELD_INVALID", 422)
        if not eligible(item):
            raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
        token = body["confirmation_token"]
        try:
            expires = int(token.split(".", 1)[0])
            valid = expires > datetime.now(UTC).timestamp() and hmac.compare_digest(
                token, signed(row, actor, project, expires)
            )
        except ValueError, AttributeError, TypeError:
            valid = False
        if not valid:
            raise AccountError("STATE_CONFIRMATION_STALE", 409)
        require_consistent_title(conn, project["id"], identity, item["title"])
        item.update(
            confirmation_status="confirmed",
            confirmed_revision=item["revision"],
            confirmed_at=stamp,
            confirmed_by=str(actor),
            revision=str(uuid4()),
            updated_at=stamp,
        )
        result = dict(
            value=item,
            original_request_id=request_id,
            expires_at=(datetime.fromisoformat(stamp) + timedelta(hours=24)).isoformat(),
        )
        decisions[receipt_key] = dict(fingerprint=digest, result=result)
    else:
        if (
            set(body) - {"expected_revision", "title", "source_note", "selected_candidate_id"}
            or len(body) == 1
        ):
            raise AccountError("VALIDATION_FIELD_INVALID", 422)
        for field, limit in (("title", 500), ("source_note", 10000)):
            if field in body and (
                not isinstance(body[field], str)
                or not body[field].strip()
                or len(body[field]) > limit
                or "\x00" in body[field]
            ):
                raise AccountError("VALIDATION_FIELD_INVALID", 422)
        if "selected_candidate_id" in body:
            candidate = next(
                (
                    c
                    for c in item["metadata_candidates"]
                    if c["id"] == body["selected_candidate_id"]
                ),
                None,
            )
            if not candidate:
                raise AccountError("VALIDATION_FIELD_INVALID", 422)
            item["selected_candidate_id"] = candidate["id"]
            if candidate["metadata"]["title"]:
                item["title"] = candidate["metadata"]["title"]
        item.update({k: body[k] for k in ("title", "source_note") if k in body})
        item.update(
            confirmation_status="unconfirmed",
            confirmed_revision=None,
            confirmed_by=None,
            confirmed_at=None,
            revision=str(uuid4()),
            updated_at=stamp,
            modified_by=str(actor),
            modified_at=stamp,
        )
        if (item["title"] or "").strip():
            item["resolution_status"] = "resolved"
            item["preparation_notices"] = [
                n for n in item["preparation_notices"] if n["reason"] != "missing_title"
            ]
        result = detail(dict(row, supplement=item), actor, project)
    conn.execute(uploads.update().where(*match).values(supplement=item, decisions=decisions))
    return result
