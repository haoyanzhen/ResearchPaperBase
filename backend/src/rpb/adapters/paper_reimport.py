"""Explicitly bind a fresh candidate to one removed ProjectPaper revision."""

from typing import Any
from uuid import UUID

import sqlalchemy as sa

from rpb.adapters import paper_deduplication as dedup
from rpb.adapters import paper_screening as screening
from rpb.adapters.knowledge_baseline_papers import pinned_revisions
from rpb.adapters.knowledge_paper_tables import paper_revisions, version_paper_pins
from rpb.adapters.llm import require_revision
from rpb.adapters.published_removals import removed_associations
from rpb.adapters.search_terms import now
from rpb.modules.account_config.application.ports import AccountError
from rpb.modules.construction.domain.paper_identity import normalized_paper_title
from rpb.modules.construction.domain.runs import RunInputError


def history(conn: Any, run: Any) -> dict[str, list[dict[str, str]]]:
    base = run["input_snapshot"]["base_knowledge_version_id"]
    if base is None:
        return {}
    project = UUID(run["project_id"])
    active = {
        str(asset)
        for asset in conn.scalars(
            pinned_revisions(project, UUID(base)).with_only_columns(
                paper_revisions.c.project_paper_id
            )
        )
    }
    retired = removed_associations(conn, project, "paper", active)
    if not retired:
        return {}
    pins = {(parent, UUID(row["base_asset_revision"])) for row, _, parent in retired.values()}
    rows = {
        (row.version_id, row.id): row
        for row in conn.execute(
            sa.select(
                version_paper_pins.c.version_id,
                paper_revisions.c.id,
                paper_revisions.c.project_paper_id,
                paper_revisions.c.content["metadata"]["title"].astext.label("title"),
            )
            .join(
                paper_revisions,
                sa.and_(
                    paper_revisions.c.project_id == version_paper_pins.c.project_id,
                    paper_revisions.c.id == version_paper_pins.c.paper_revision_id,
                ),
            )
            .where(
                version_paper_pins.c.project_id == project,
                sa.tuple_(
                    version_paper_pins.c.version_id, version_paper_pins.c.paper_revision_id
                ).in_(pins),
            )
        )
    }
    groups: dict[str, list[dict[str, str]]] = {}
    for asset, (removal, version, parent) in retired.items():
        row = rows.get((parent, UUID(removal["base_asset_revision"])))
        if row is None or str(row.project_paper_id) != asset:
            continue
        try:
            key = normalized_paper_title(row.title)
        except RunInputError:
            continue
        groups.setdefault(key, []).append(
            {
                "asset_id": asset,
                "asset_revision": str(row.id),
                "removal_id": removal["id"],
                "removed_in_version_id": str(version),
                "title": row.title,
            }
        )
    return groups


def annotate(conn: Any, run: Any) -> None:
    groups = history(conn, run)
    for candidate in run["candidates"]:
        targets = groups.get(dedup.title_key(candidate) or "")
        if targets:
            candidate["reimport_targets"] = targets


def accept(conn: Any, run: Any, body: Any, actor: Any) -> Any:
    screening.writable(run)
    if run["phase"] != "screening":
        raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
    if (
        set(body)
        != {"run_id", "candidate_id", "expected_revision", "target", "explicit_confirmation"}
        or body["explicit_confirmation"] is not True
        or not isinstance(body["target"], dict)
    ):
        raise AccountError("VALIDATION_FIELD_INVALID", 422)
    item = next((c for c in run["candidates"] if c["id"] == body["candidate_id"]), None)
    if item is None:
        raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
    require_revision(item["revision"], body["expected_revision"])
    target = body["target"]
    targets = history(conn, run).get(dedup.title_key(item) or "", [])
    if target not in targets or any(
        c.get("reimport_confirmation", {}).get("target", {}).get("asset_id") == target["asset_id"]
        for c in run["candidates"]
    ):
        raise AccountError("STATE_CONFIRMATION_STALE", 409)
    # Give the selected historical identity its own group without copying any old analysis.
    dedup.correct(
        run,
        {
            "run_id": run["id"],
            "candidate_id": item["id"],
            "expected_revision": item["revision"],
            "decision": "distinct",
            "reason": "人工确认重新导入已移除论文",
        },
        actor,
    )
    item["reimport_confirmation"] = {"target": target, "actor_id": str(actor), "at": now()}
    return item
