"""Revision-bound impact previews for changes to an existing outline."""

from collections.abc import Iterable
from typing import Any
from uuid import UUID

from rpb.adapters.review_protection import confirmation


def outline_impact(
    run: dict[str, Any],
    actor: UUID,
    action: str,
    version: UUID | str,
    changes: dict[str, Any],
    authority_epoch: int,
    impacted_chapter_ids: Iterable[str],
    *,
    token: str | None = None,
) -> dict[str, Any]:
    state = run["data"]
    outline = state["outline"]
    project_id, run_id = str(run["project_id"]), str(run["id"])
    root = f"/api/v1/projects/{project_id}/review-runs/{run_id}"

    def ref(kind: str, identity: str, revision: str, path: str) -> dict[str, str]:
        return {
            "type": kind,
            "id": identity,
            "project_id": project_id,
            "revision": revision,
            "read_url": root + path,
        }

    outline_ref = ref("review_outline", run_id, outline["revision"], "/outline")
    affected = [
        {
            "kind": "content_change",
            "operation": "replace" if action == "generate" else "edit",
            "object": outline_ref,
            "content_state": outline["content_state"],
            "content_scope": ["outline"],
            "reason": "成功保存后将更新当前大纲修订。",
        }
    ]
    retained: list[dict[str, Any]] = [
        {
            "kind": "protected_scope",
            "scope": "historical_evidence",
            "reason": "保留旧稿、原引用、审查记录和历次确认。",
        }
    ]
    targets = [(outline, outline_ref)]
    for identity in sorted(impacted_chapter_ids):
        chapter = state["chapters"][identity]
        item = ref("review_chapter", identity, chapter["revision"], "/chapters/" + identity)
        if chapter["content"]:
            retained.append(
                {"kind": "object", "object": item, "reason": "保留章节正文、引用和历史审查。"}
            )
        targets.append((chapter, item))

    for target, item in targets:
        if target["confirmed_revision"]:
            affected.append(
                {
                    "kind": "confirmation_invalidation",
                    "object": item,
                    "confirmation_revision": target["confirmed_revision"],
                    "reason": "更新大纲后，此确认仅作为历史记录保留。",
                }
            )
    final_id = state.get("current_final_id")
    if final_id:
        final = state["finals"][final_id]
        retained.append(
            {
                "kind": "object",
                "object": ref("review_final", final_id, final["revision"], "/finals/" + final_id),
                "reason": "保留原终稿及其来源；变更后该稿不再满足当前大纲的完成条件。",
            }
        )
    preview = confirmation(
        run,
        outline,
        actor,
        action,
        str(version),
        {
            "changes": changes,
            "authority_epoch": str(authority_epoch),
            "affected": affected,
            "retained": retained,
            "brief_revision": state["brief_source_id"],
            "outline_confirmation": state.get("confirmation"),
            "assessment_id": outline.get("assessment_id"),
        },
        token=token,
    )
    preview.update(affected_items=affected, retained_items=retained)
    return preview
