"""Chapter identity, human content states and revision-scoped authorization."""

import hashlib
import hmac
import json
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from rpb.adapters.review_citations import chapter_reference_map, citation_layout
from rpb.adapters.search_terms import classification, policy_view
from rpb.modules.account_config.application.ports import AccountError


def review_access_snapshot(state, actor, project, identities):
    policy = policy_view(state, actor, project)
    sources = {identity: classification(state, project, identity) for identity in identities}
    return {
        "policy_revision": policy["revision"],
        "mode": policy["mode"],
        "sources": {
            identity: {"revision": record["revision"], "classification": record["classification"]}
            for identity, record in sources.items()
        },
        "policy_offset": len(state.get("policy_audit", ())),
        "classification_offset": len(state.get("classification_audit", ())),
    }


def review_access_continued(snapshot, state, actor, project):
    """Replay relevant policy changes since a trusted read/admission, detecting ABA."""
    current = review_access_snapshot(state, actor, project, snapshot["sources"])
    if (
        current["policy_offset"] < snapshot["policy_offset"]
        or current["classification_offset"] < snapshot["classification_offset"]
    ):
        return False
    events = [
        (None, entry)
        for entry in state.get("policy_audit", ())[snapshot["policy_offset"] :]
        if entry["user_id"] == str(actor)
    ]
    events.extend(
        (identity, entry)
        for entry in state.get("classification_audit", ())[snapshot["classification_offset"] :]
        if (identity := entry["source"]["source_id"]) in snapshot["sources"]
    )
    sources = dict(snapshot["sources"])
    mode, revision = snapshot["mode"], snapshot["policy_revision"]
    sequences = [entry.get("access_sequence") for _, entry in events]
    if any(type(sequence) is not int for sequence in sequences) or len(sequences) != len(
        set(sequences)
    ):
        return False
    for identity, entry in sorted(events, key=lambda event: event[1]["access_sequence"]):
        if identity is None:
            mode, revision = entry["mode"], entry["revision"]
        else:
            sources[identity] = {
                "classification": entry["classification"],
                "revision": entry["revision"],
            }
        if mode == "public_only" and any(s["classification"] != "public" for s in sources.values()):
            return False
    return (mode, revision, sources) == (
        current["mode"],
        current["policy_revision"],
        current["sources"],
    )


def pending_chapter(entry: dict[str, Any]) -> dict[str, Any]:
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


def protected(chapter: dict[str, Any]) -> bool:
    return bool(
        chapter["content"]
        and chapter["content"]["content_state"] in ("manual_confirm", "manual_edit")
    )


def confirmation(
    run: dict[str, Any],
    target: dict[str, Any],
    owner: UUID,
    action: str,
    version: str | None,
    parameters: dict[str, Any],
    *,
    token: str | None = None,
    risks: Iterable[str] = (),
) -> dict[str, Any]:
    final = action in {"generate_components", "reject", "finalize"}
    chapter = "id" in target and not final
    identity = target["id"] if chapter or final else str(run["id"])
    target_type = "review_chapter" if chapter else "review_outline"
    if final:
        target_type = "review_final"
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
    if run["data"].get("brief_history"):
        basis.append(run["data"]["brief_source_id"])
    if chapter:
        if run["data"].get("outline_history"):
            basis.append(run["data"]["outline"]["revision"])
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
    if final and (action == "reject" or protected(target)):
        affected.append(
            {
                "kind": "content_change",
                "operation": "reject" if action == "reject" else "replace",
                "content_state": target["content"]["content_state"],
                "content_scope": parameters["components"],
                "reason": "此稿将禁止编辑与下载。"
                if action == "reject"
                else "重新汇总将替换当前稿的全文、摘要与参考文献。"
                if action == "finalize"
                else "将替换所选终稿组件。",
                "object": {
                    "type": target_type,
                    "id": identity,
                    "project_id": str(run["project_id"]),
                    "revision": target["revision"],
                    "read_url": (
                        f"/api/v1/projects/{run['project_id']}/review-runs/"
                        f"{run['id']}/finals/{identity}"
                    ),
                },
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
                "reason": "保留其他已接受稿件与历史诊断。"
                if action == "reject"
                else "新稿成功提交前保留当前正文。",
            }
        ]
        if affected
        else [],
        "blocked_reasons": [],
    }


def verify(
    preview_args: tuple[dict[str, Any], dict[str, Any], UUID, str, str | None, dict[str, Any]],
    body: dict[str, Any],
    risk_ids: Iterable[str] = (),
) -> None:
    if not body.get("confirmation_token"):
        raise AccountError("STATE_CONFIRMATION_REQUIRED", 409)
    confirmation(*preview_args, token=body["confirmation_token"], risks=risk_ids)
    if sorted(body.get("acknowledged_risk_ids", [])) != sorted(set(risk_ids)):
        raise AccountError("VALIDATION_FIELD_INVALID", 422)


def review_issues(
    advice: Iterable[dict[str, Any]], version: str, revision: str, kind: str
) -> list[dict[str, Any]]:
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
    tokens, _ = citation_layout(chapter["content"]["content"])
    labels = {label for _, _, label in tokens}
    registered = chapter_reference_map(chapter).keys()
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
