"""Apply an explicitly scoped human outline revision without rewriting chapter bodies."""

import copy
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from rpb.adapters.research_turns import stamp
from rpb.adapters.review_protection import pending_chapter
from rpb.modules.account_config.application.ports import AccountError

PLAN_FIELDS = ("id", "title", "type", "order", "required", "key_points")


def outline_assessment_record(
    outline: dict[str, Any], identity: str, version: str, at: str
) -> dict[str, Any]:
    return {
        "id": identity,
        "content_revision": outline["revision"],
        "knowledge_version_id": version,
        "created_at": at,
        "issues": copy.deepcopy(outline["review_issues"]),
        "chapters": [
            {key: copy.deepcopy(chapter[key]) for key in ("id", "support_summary", "risk_codes")}
            for chapter in outline["chapters"]
        ],
    }


def retain_current_assessment(outline: dict[str, Any]) -> list[dict[str, Any]]:
    history: list[dict[str, Any]] = outline.setdefault("review_history", [])
    if not history and not outline.get("assessment_required"):
        history.append(
            outline_assessment_record(
                outline,
                str(uuid4()),
                outline["knowledge_version_id"],
                outline["trace"]["at"],
            )
        )
    return history


def outline_changes(
    outline: dict[str, Any], request: dict[str, Any]
) -> tuple[dict[str, Any], set[str]]:
    values = {
        key: request[key]
        for key in ("title", "abstract_prompt")
        if request.get(key) is not None and request[key] != outline[key]
    }
    old = {item["id"]: {key: item[key] for key in PLAN_FIELDS} for item in outline["chapters"]}
    affected = set(old) if values else set()
    if request.get("chapters") is not None:
        plans = sorted(request["chapters"], key=lambda entry: entry["order"])
        existing = {entry["id"]: entry for entry in plans if entry.get("id")}
        if existing.keys() - old.keys():
            raise AccountError("VALIDATION_FIELD_INVALID", 422)
        if plans != sorted(old.values(), key=lambda entry: entry["order"]):
            values["chapters"] = plans
            affected.update(key for key in old if old[key] != existing.get(key))
    if not values:
        raise AccountError("VALIDATION_FIELD_INVALID", 422)
    return values, affected


def apply_outline_edit(
    state: dict[str, Any],
    values: dict[str, Any],
    affected: set[str],
    revision: str,
    actor: UUID,
    now: datetime,
) -> None:
    outline = state["outline"]
    retain_current_assessment(outline)
    deps = state["outline_dependencies"]
    state.setdefault("outline_history", []).append(
        {"outline": copy.deepcopy(outline), "dependencies": copy.deepcopy(deps)}
    )
    if state.get("confirmation"):
        state.setdefault("outline_confirmation_history", []).append(state.pop("confirmation"))
    entries = []
    current = state["chapters"]
    for plan in values.get("chapters", outline["chapters"]):
        identity = plan.get("id") or str(uuid4())
        entry = {**plan, "id": identity, "support_summary": "", "risk_codes": []}
        entries.append(entry)
        if identity not in current:
            current[identity] = pending_chapter(entry)
        elif identity in affected:
            chapter = current[identity]
            if chapter["confirmed_revision"]:
                chapter.update(confirmed_revision=None, outline_reconfirmation_required=True)
            chapter.update(title=entry["title"], required=entry["required"])
    for identity in set(current) - {entry["id"] for entry in entries}:
        state.setdefault("retired_chapters", {})[identity] = current.pop(identity)
    outline.update({key: value for key, value in values.items() if key != "chapters"})
    outline.pop("assessment_id", None)
    outline.update(
        revision=revision,
        content_state="manual_edit",
        confirmed_revision=None,
        chapters=entries,
        review_issues=[],
        assessment_required=True,
        review_source_id=revision,
        trace={
            "actor_id": str(actor),
            "at": stamp(now),
            "source_action": "Review.EditOutline",
            "content_revision": revision,
        },
    )
    refs = dict(deps["source_revisions"])
    refs[revision] = revision
    state["outline_dependencies"] = {"source_ids": sorted(refs), "source_revisions": refs}
