"""Run-local identity decisions for materials discovered during a search."""

from typing import Any
from uuid import UUID, uuid4

from rpb.adapters import paper_screening
from rpb.adapters.llm import require_revision
from rpb.adapters.material_reimport import active_materials
from rpb.adapters.search_terms import now
from rpb.modules.account_config.application.ports import AccountError
from rpb.modules.construction.domain.material_identity import (
    material_format_group,
    normalized_material_title,
)


def count_candidates(run: Any) -> int:
    return sum(
        candidate["availability"] == "download_hint"
        for candidate in run.get("retrieved_materials", [])
    )


def summary(run: Any) -> dict[str, int] | None:
    if run.get("phase") not in {
        "screening",
        "processing",
        "analysis",
        "ingestion_preview",
    } or not run.get("retrieved_materials"):
        return None
    states = [
        (candidate.get("deduplication") or {}).get("state")
        for candidate in run["retrieved_materials"]
        if candidate["availability"] == "download_hint"
    ]
    return {
        "unique_count": states.count("distinct"),
        "duplicate_count": sum(state in {"match", "match_existing"} for state in states),
        "unresolved_count": sum(state in {None, "needs_existing_resolution"} for state in states),
    }


def initialize(conn: Any, run: Any) -> None:
    materials = run.get("retrieved_materials", [])
    if not materials:
        return
    # The Run holds the Project's writing slot throughout retrieval and confirmation.
    existing: dict[tuple[str, str], list[str]] = {}
    for row in active_materials(conn, UUID(run["project_id"])):
        key = (material_format_group(row.format), normalized_material_title(row.title))
        existing.setdefault(key, []).append(str(row.asset_id))
    leaders: dict[tuple[str, str], str] = {}
    corrected_keys = {
        (decision["format_group"], decision["normalized_title"])
        for candidate in materials
        if (decision := candidate.get("deduplication")) and decision.get("origin") == "human"
    }
    for candidate in materials:
        title = normalized_material_title(candidate["title"] or "")
        content_format = candidate["content_format"]
        if not title or candidate["availability"] != "download_hint":
            continue
        key = (material_format_group(content_format), title)
        if candidate.get("deduplication"):
            if key not in corrected_keys:
                leaders.setdefault(key, candidate["id"])
            continue
        leader = leaders.setdefault(key, candidate["id"])
        matched = existing.get(key, [])
        candidate["revision"] = str(uuid4())
        candidate["deduplication"] = {
            "normalized_title": title,
            "format_group": key[0],
            "state": (
                "match"
                if leader != candidate["id"]
                else "match_existing"
                if len(matched) == 1
                else "needs_existing_resolution"
                if matched
                else "distinct"
            ),
            "matched_candidate_id": leader if leader != candidate["id"] else None,
            "matched_project_asset_id": matched[0] if len(matched) == 1 else None,
        }


def separate(run: Any, candidate: Any, body: Any, actor: Any) -> Any:
    paper_screening.writable(run)
    if set(body) != {"run_id", "candidate_id", "expected_revision", "decision", "reason"}:
        raise AccountError("VALIDATION_FIELD_INVALID", 422)
    reason = body["reason"]
    if (
        body["decision"] != "distinct"
        or not isinstance(reason, str)
        or not 1 <= len(reason.strip()) <= 10000
    ):
        raise AccountError("VALIDATION_FIELD_INVALID", 422)
    require_revision(candidate["revision"], body["expected_revision"])
    decision = candidate.get("deduplication")
    if not decision or decision["state"] not in {
        "match",
        "match_existing",
        "needs_existing_resolution",
    }:
        raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
    dependents = [
        item
        for item in run["retrieved_materials"]
        if (item.get("deduplication") or {}).get("matched_candidate_id") == candidate["id"]
    ]
    if dependents:
        successor, *remaining = dependents
        successor["deduplication"].update(
            state=decision["state"],
            matched_candidate_id=None,
            matched_project_asset_id=decision["matched_project_asset_id"],
        )
        successor["revision"] = str(uuid4())
        for item in remaining:
            item["deduplication"]["matched_candidate_id"] = successor["id"]
            item["revision"] = str(uuid4())
    decision.setdefault("history", []).append(
        {
            "decision": "distinct",
            "reason": reason.strip(),
            "actor_id": str(actor),
            "at": now(),
            "matched_candidate_id": decision["matched_candidate_id"],
            "matched_project_asset_id": decision["matched_project_asset_id"],
        }
    )
    decision.update(
        state="distinct",
        origin="human",
        matched_candidate_id=None,
        matched_project_asset_id=None,
    )
    candidate["revision"] = str(uuid4())
    # Retrieved leads do not enter paper processing or the publication closure.
    # Refresh the step proof without discarding the unrelated paper work.
    run["waiting"] = {"id": str(uuid4()), "revision": str(uuid4())}
    return candidate
