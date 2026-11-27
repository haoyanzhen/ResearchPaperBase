"""Chapter identity, human content states and revision-scoped authorization."""

import hashlib
import hmac
import json
import re
from datetime import UTC, datetime, timedelta
from uuid import NAMESPACE_URL, uuid4, uuid5

from rpb.modules.account_config.application.ports import AccountError


def pending_chapter(entry):
    return {
        "id": entry["id"],
        "revision": str(uuid4()),
        "title": entry["title"],
        "required": entry["required"],
        "knowledge_version_id": None,
        "content": None,
        "trace": None,
        "confirmed_revision": None,
        "evidence": [],
        "review_history": [],
    }


def write_content(chapter, markdown, actor, action, now):
    revision = str(uuid4())
    state = "manual_edit" if actor else "agent_draft"
    trace = {
        "actor_id": str(actor) if actor else None,
        "at": now,
        "source_action": action,
        "content_revision": revision,
    }
    chapter.update(
        revision=revision,
        confirmed_revision=None,
        trace=trace,
        content={
            "content": markdown,
            "revision": revision,
            "content_state": state,
            "last_modified_by": trace["actor_id"],
            "last_modified_at": now,
            "source_action": action,
        },
    )


def protected(chapter):
    return bool(
        chapter["content"]
        and chapter["content"]["content_state"] in ("manual_confirm", "manual_edit")
    )


def confirmation(run, target, owner, action, version, parameters, *, token=None, risks=()):
    chapter = "id" in target
    identity = target["id"] if chapter else str(run["id"])
    target_type = "review_chapter" if chapter else "review_outline"
    risk_ids = sorted(set(risks))
    basis = [
        action,
        str(owner),
        str(run["project_id"]),
        str(run["id"]),
        identity,
        target["revision"],
        version,
        parameters,
        risk_ids,
    ]
    if chapter:
        basis.extend(
            [
                target["confirmed_revision"],
                target["content"]["content_state"] if target["content"] else None,
            ]
        )
    basis_hash = hashlib.sha256(json.dumps(basis, sort_keys=True).encode()).hexdigest()
    try:
        expires = (
            token.rsplit(".", 1)[0]
            if token is not None
            else (datetime.now(UTC) + timedelta(minutes=10)).isoformat()
        )
        signature = hmac.new(
            run["data"]["secret"].encode(), (expires + basis_hash).encode(), "sha256"
        ).hexdigest()
        valid = expires + "." + signature
        if token is not None and (
            datetime.fromisoformat(expires) <= datetime.now(UTC)
            or not hmac.compare_digest(token, valid)
        ):
            raise ValueError()
    except TypeError, ValueError, AttributeError:
        raise AccountError("STATE_CONFIRMATION_STALE", 409) from None
    chapter_url = (
        f"/api/v1/projects/{run['project_id']}/review-runs/{run['id']}/chapters/{identity}"
    )
    affected = []
    if chapter and action == "generate" and protected(target):
        affected.append(
            {
                "kind": "content_change",
                "operation": "replace",
                "content_state": target["content"]["content_state"],
                "content_scope": ["chapter"],
                "reason": "将替换当前章节正文。",
                "object": {
                    "type": target_type,
                    "id": identity,
                    "project_id": str(run["project_id"]),
                    "revision": target["revision"],
                    "read_url": chapter_url,
                },
            }
        )
        if target["confirmed_revision"]:
            affected.append(
                {
                    "kind": "confirmation_invalidation",
                    "object": affected[0]["object"],
                    "confirmation_revision": target["confirmed_revision"],
                    "reason": "新稿成功提交后，当前章节的确认失效。",
                }
            )
    return {
        "confirmation_id": str(uuid5(NAMESPACE_URL, valid)),
        "action": action,
        "target": {"type": target_type, "id": identity},
        "subject_revision": target["revision"],
        "impact_revision": basis_hash,
        "candidate_revision": None,
        "knowledge_version_id": version,
        "risks": [{"id": x, "message": "此大纲包含支撑不足的章节：" + x} for x in risk_ids],
        "expires_at": expires,
        "confirmation_token": valid,
        "affected_items": affected,
        "retained_items": [
            {
                "kind": "protected_scope",
                "scope": "existing_content",
                "reason": "新稿成功提交前保留当前正文。",
            }
        ]
        if affected
        else [],
        "blocked_reasons": [],
    }


def verify(preview_args, body, risk_ids=()):
    if not body.get("confirmation_token"):
        raise AccountError("STATE_CONFIRMATION_REQUIRED", 409)
    confirmation(*preview_args, token=body["confirmation_token"], risks=risk_ids)
    if sorted(body.get("acknowledged_risk_ids", [])) != sorted(set(risk_ids)):
        raise AccountError("VALIDATION_FIELD_INVALID", 422)


def review_issues(advice, version, revision, kind):
    return [
        {
            "id": str(uuid4()),
            "revision": str(uuid4()),
            "knowledge_version_id": version,
            "source_revision": revision,
            "kind": kind,
            "description": issue["description"],
            "suggestion": issue.get("suggestion"),
            "resolution": "open",
            "actor_id": None,
            "resolved_at": None,
        }
        for issue in advice
    ]


def check_edited_markers(chapter):
    labels = set(re.findall(r"\[([0-9]+)\]", chapter["content"]["content"]))
    registered = {str(index) for index in range(1, len(chapter["evidence"]) + 1)}
    advice = [
        {
            "description": f"引用标记 [{label}] 缺少已登记的证据。",
            "suggestion": "核对该标记与原文。",
        }
        for label in sorted(labels - registered)
    ]
    chapter["citation_issues"] = review_issues(
        advice, chapter["knowledge_version_id"], chapter["revision"], "citation_link"
    )
