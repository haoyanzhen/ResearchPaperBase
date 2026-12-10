"""Run-local identity decisions for materials discovered during a search."""

from typing import Any
from uuid import UUID, uuid4

from rpb.adapters.material_reimport import active_materials
from rpb.modules.construction.domain.material_identity import (
    material_format_group,
    normalized_material_title,
)


def count_candidates(run: Any) -> int:
    return sum(
        candidate["availability"] == "download_hint"
        for candidate in run.get("retrieved_materials", [])
    )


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
    for candidate in materials:
        title = normalized_material_title(candidate["title"] or "")
        content_format = candidate["content_format"]
        if not title or candidate["availability"] != "download_hint":
            continue
        key = (material_format_group(content_format), title)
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
