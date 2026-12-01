"""Impact of a proposed manual change to a saved Review Run brief."""

from rpb.adapters.review_protection import confirmation


def brief_impact(run, current, actor, changes, authority_epoch, token=None):
    run_id = str(run["id"])
    project_id = str(run["project_id"])
    root = f"/api/v1/projects/{project_id}/review-runs/{run_id}"
    state = run["data"]

    def ref(kind, identity, revision, suffix):
        return {
            "type": kind,
            "id": identity,
            "project_id": project_id,
            "revision": revision,
            "read_url": f"{root}/{suffix}",
        }

    affected = [
        {
            "kind": "content_change",
            "operation": "edit",
            "content_state": "manual_edit",
            "content_scope": ["brief"],
            "reason": "保存修改后的用户输入。",
            "object": ref("review_brief", run_id, current["revision"], "brief"),
        }
    ]
    retained = [
        {
            "kind": "protected_scope",
            "scope": "historical_evidence",
            "reason": "保留旧简报、扩写结果和历次确认。",
        }
    ]
    outline = state["outline"]
    targets = []
    if outline:
        targets.append((outline, ref("review_outline", run_id, outline["revision"], "outline")))
    for chapter in state["chapters"].values():
        if chapter["content"]:
            targets.append(
                (
                    chapter,
                    ref(
                        "review_chapter",
                        chapter["id"],
                        chapter["revision"],
                        f"chapters/{chapter['id']}",
                    ),
                )
            )
    for target, item in targets:
        retained.append({"kind": "object", "object": item, "reason": "保留当前内容及修订。"})
        if target["confirmed_revision"]:
            affected.append(
                {
                    "kind": "confirmation_invalidation",
                    "object": item,
                    "confirmation_revision": target["confirmed_revision"],
                    "reason": "简报变更后须重新确认此来源。",
                }
            )
    preview = confirmation(
        run,
        {"revision": current["revision"]},
        actor,
        "edit",
        current["knowledge_version_id"],
        {
            "brief_changes": changes,
            "authority_epoch": str(authority_epoch),
            "affected": affected,
            "retained": retained,
            "run_revision": str(run["revision"]),
        },
        token=token,
    )
    preview.update(
        target={"type": "review_brief", "id": run_id},
        affected_items=affected,
        retained_items=retained,
    )
    return preview
