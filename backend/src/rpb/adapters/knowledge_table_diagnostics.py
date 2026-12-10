"""Attach source-bound, pending PDF diagnostics before an already blocked build fails."""

import json
from typing import Any
from uuid import UUID

import sqlalchemy as sa

from rpb.adapters.knowledge_object_stage import require_build_protection
from rpb.adapters.knowledge_paper_tables import objects
from rpb.adapters.pdf_table_runtime import inspect_isolated_tables
from rpb.modules.account_config.application.ports import AccountError

AUDIT_LIMIT = 8_000_000


def enrich_pending_review(
    store: Any,
    files: Any,
    project_id: UUID,
    run_id: UUID,
    attempt_id: UUID,
    run: Any,
    materials: list[Any],
    review: Any,
    permit: Any,
) -> None:
    used = 0
    assets = review.table_structure_review["assets"]
    fallback = {
        "status": "pending",
        "publication_allowed": False,
        "reason": "layout_diagnostic_budget_exceeded",
    }
    reserve = len(json.dumps(fallback).encode())
    if len(assets) * reserve > AUDIT_LIMIT:
        review.table_structure_review["layout_source_status"] = "diagnostic_budget_exceeded"
        return
    for index, asset in enumerate(assets):
        material = next(m for m in materials if m["identity"]["asset_id"] == asset["asset_id"])
        text_object = material["object"]
        revision_column = (
            objects.c.material_revision_id
            if text_object["material_revision_id"] is not None
            else objects.c.paper_revision_id
        )
        report = {
            "status": "pending",
            "publication_allowed": False,
            "reason": "layout_source_unavailable",
        }
        try:
            # Recheck the frozen inputs, authority, lease, and claim before reading/dispatch.
            with permit():
                with store.account.engine.connect() as conn:
                    obj = (
                        conn.execute(
                            sa.select(objects).where(
                                objects.c.project_id == project_id,
                                revision_column == UUID(material["identity"]["asset_revision"]),
                                objects.c.attempt_id == attempt_id,
                                objects.c.kind == "file",
                            )
                        )
                        .mappings()
                        .one_or_none()
                    )
                    if obj is not None:
                        require_build_protection(
                            conn,
                            project_id,
                            obj["id"],
                            run_id,
                            attempt_id,
                            run["slot_epoch"],
                            run["lease_until"],
                        )
                        raw = files.read(project_id, attempt_id, obj["id"], obj["sha256"])
                        if len(raw) != obj["size_bytes"] or not raw.startswith(b"%PDF-"):
                            raise ValueError("source size mismatch")
                        pages = [
                            dict(page=p["page"], start=p["start_offset"], end=p["end_offset"])
                            for p in text_object["locators"]
                        ]
                        report = inspect_isolated_tables(
                            raw,
                            material["text"],
                            pages,
                            text_revision=str(text_object["id"]),
                        )
            # A late result cannot authorize either diagnostics or publication.
            with permit():
                pass
        except AccountError, OSError, ValueError:
            # Preserve the original blocked-build failure; the final failure writer
            # independently enforces execution fences and rejects stale audit writes.
            report = {
                "status": "pending",
                "publication_allowed": False,
                "reason": "layout_source_unavailable_or_fence_changed",
            }
        size = len(json.dumps(report, ensure_ascii=False).encode())
        if used + size + (len(assets) - index - 1) * reserve > AUDIT_LIMIT:
            report = {
                "status": "pending",
                "publication_allowed": False,
                "reason": "layout_diagnostic_budget_exceeded",
            }
            size = len(json.dumps(report).encode())
        asset["layout_source"] = report
        used += size
