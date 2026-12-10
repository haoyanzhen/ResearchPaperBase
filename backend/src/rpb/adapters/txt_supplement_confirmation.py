"""Metadata correction and explicit, revision-bound confirmation of a TXT supplement."""

import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

import sqlalchemy as sa

from rpb.adapters.llm import require_revision
from rpb.adapters.material_reimport import active_materials, reimport_target, removed_materials
from rpb.adapters.txt_supplements import uploads
from rpb.modules.account_config.application.ports import AccountError
from rpb.modules.construction.domain.material_identity import (
    MATERIAL_MEDIA_TYPES,
    material_format_group,
    normalized_material_title,
)

REIMPORT_RISK = "REIMPORT_REMOVED_MATERIAL"


def require_consistent_title(
    conn: Any, project_id: Any, identity: Any, item: Any, active: list[Any]
) -> None:
    # The caller holds the project row lock through confirmation and commit.
    key = normalized_material_title(item["title"])
    if not key:
        return
    group = material_format_group(item["content_format"])
    formats = [fmt for fmt in MATERIAL_MEDIA_TYPES if material_format_group(fmt) == group]
    current_digest = (
        sa.select(uploads.c.prepared["sha256"].astext)
        .where(uploads.c.project_id == project_id, uploads.c.id == identity)
        .scalar_subquery()
    )
    conflicts = sa.select(uploads.c.supplement["title"].astext).where(
        uploads.c.project_id == project_id,
        uploads.c.id != identity,
        uploads.c.supplement["content_format"].astext.in_(formats),
        uploads.c.supplement["confirmation_status"].astext == "confirmed",
        sa.or_(
            uploads.c.supplement["inclusion_status"].astext.not_in(("published", "duplicate")),
            uploads.c.id.in_([UUID(row.supplement_id) for row in active if row.supplement_id]),
        ),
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
        and item["content_format"] in MATERIAL_MEDIA_TYPES
        and item["confirmation_status"] == "unconfirmed"
        and item["inclusion_status"] == "pending"
    )


def signed(row: Any, actor: Any, project: Any, expires: int, target: Any = None) -> str:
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
    if target:
        basis.append(target)
    signature = hmac.new(row["signing_key"].encode(), json.dumps(basis).encode(), "sha256")
    return f"{expires}.{signature.hexdigest()}"


def detail(conn: Any, row: Any, actor: Any, project: Any) -> dict[str, Any]:
    from rpb.adapters.paper_supplements import ready

    item = dict(row["supplement"], confirmations=[])
    paper = item["kind"] == "paper"
    if project["status"] == "active" and (ready(item) if paper else eligible(item)):
        target = None
        if not paper:
            active = active_materials(conn, project["id"])
            try:
                target = reimport_target(item, removed_materials(conn, project["id"], active))
            except AccountError:
                item["reimport_selection_required"] = True
                return item
        expires = int(datetime.now(UTC).timestamp()) + 900
        token = signed(row, actor, project, expires, target)
        if target:
            item["reimport_target"] = target
        item["confirmations"] = [
            dict(
                confirmation_id=str(uuid5(NAMESPACE_URL, token)),
                action="confirm_supplement",
                target=dict(type="supplement", id=item["id"]),
                subject_revision=item["revision"],
                impact_revision=item["revision"],
                knowledge_version_id=None,
                candidate_revision=None,
                risks=[
                    {
                        "id": REIMPORT_RISK,
                        "message": (
                            "该资料曾从项目移除。请确认以本次上传重新纳入，发布后才会生成新修订。"
                        ),
                    }
                ]
                if target
                else [],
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
        return detail(conn, row, actor, project)
    from rpb.adapters import paper_supplements

    item = row["supplement"]
    paper = item["kind"] == "paper"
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
        if set(body) != {
            "expected_revision",
            "confirmation_token",
            "acknowledged_risk_ids",
        } or not isinstance(body["acknowledged_risk_ids"], list):
            raise AccountError("VALIDATION_FIELD_INVALID", 422)
        if not (paper_supplements.ready(item) if paper else eligible(item)):
            raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
        active = [] if paper else active_materials(conn, project["id"])
        target = (
            None if paper else reimport_target(item, removed_materials(conn, project["id"], active))
        )
        token = body["confirmation_token"]
        try:
            expires = int(token.split(".", 1)[0])
            valid = expires > datetime.now(UTC).timestamp() and hmac.compare_digest(
                token, signed(row, actor, project, expires, target)
            )
        except ValueError, AttributeError, TypeError:
            valid = False
        if not valid:
            raise AccountError("STATE_CONFIRMATION_STALE", 409)
        if body["acknowledged_risk_ids"] != ([REIMPORT_RISK] if target else []):
            raise (
                AccountError("STATE_CONFIRMATION_STALE", 409)
                if target
                else AccountError("VALIDATION_FIELD_INVALID", 422)
            )
        if not paper:
            require_consistent_title(conn, project["id"], identity, item, active)
        if target:
            item["confirmed_reimport"] = target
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
        if paper:
            paper_supplements.correct(item, body)
        else:
            if (
                set(body)
                - {
                    "expected_revision",
                    "title",
                    "source_note",
                    "selected_candidate_id",
                    "reimport_asset_id",
                }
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
            if "reimport_asset_id" in body:
                try:
                    target_id = (
                        str(UUID(body["reimport_asset_id"]))
                        if body["reimport_asset_id"] is not None
                        else None
                    )
                except ValueError, TypeError, AttributeError:
                    raise AccountError("VALIDATION_FIELD_INVALID", 422) from None
                if target_id:
                    active = active_materials(conn, project["id"])
                    if target_id not in removed_materials(conn, project["id"], active):
                        raise AccountError("STATE_CONFIRMATION_STALE", 409)
                item["reimport_asset_id"] = target_id
            item.pop("confirmed_reimport", None)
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
        result = detail(conn, dict(row, supplement=item), actor, project)
    conn.execute(uploads.update().where(*match).values(supplement=item, decisions=decisions))
    return result
