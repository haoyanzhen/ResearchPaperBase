"""Project-local Construction material candidates derived from immutable input pins."""

from typing import Any
from uuid import UUID, uuid4, uuid5

import sqlalchemy as sa

from rpb.adapters.llm import require_revision
from rpb.adapters.txt_supplements import uploads
from rpb.modules.account_config.application.ports import AccountError
from rpb.modules.construction.domain.material_identity import normalized_material_title


def group_inputs(conn: Any, run: Any) -> list[dict[str, Any]]:
    pins = run["frozen_supplements"]
    digests = dict(
        conn.execute(
            sa.select(uploads.c.id, uploads.c.prepared["sha256"].astext).where(
                uploads.c.project_id == UUID(run["project_id"]),
                uploads.c.id.in_([UUID(p["supplement_id"]) for p in pins]),
                uploads.c.supplement["assigned_run_id"].astext == run["id"],
            )
        ).all()
    )
    groups = {}
    for pin in pins:
        source = pin["supplement_id"]
        key = normalized_material_title(pin["title"])
        groups.setdefault((pin["content_format"], key, None if key else source), []).append(pin)
    result = []
    for (_, key, _), members in groups.items():
        readable = [p for p in members if p["processing"]["status"] == "available"]
        hashes = {digests.get(UUID(p["supplement_id"])) for p in readable}
        state = "available"
        if not key:
            state = "missing_title"
        elif not readable or None in hashes:
            state = "unreadable"
        elif len(hashes) > 1:
            state = "title_conflict"
        source = (readable or members)[0]
        candidate_id = uuid5(UUID(run["id"]), "material:" + members[0]["supplement_id"])
        result.append(
            dict(
                id=str(candidate_id),
                revision=str(uuid5(candidate_id, members[0]["confirmed_revision"])),
                kind="material",
                title=source["title"],
                state=state,
                supplement_ids=[p["supplement_id"] for p in members],
                source_supplement_id=source["supplement_id"] if state == "available" else None,
                analysis=None,
                analysis_basis=None,
                analysis_confirmed_revision=None,
            )
        )
    return result


def verify_primary_sources(conn: Any, run: Any) -> None:
    """Check the exact file and decoded text that a human is confirming."""
    import hashlib

    from rpb.adapters.material_text import MaterialTextError, prepare_txt_bytes

    pinned = {p["supplement_id"]: p for p in run["frozen_supplements"]}
    for candidate in run["material_candidates"]:
        if candidate["state"] != "available":
            continue
        pin = pinned[candidate["source_supplement_id"]]
        row = (
            conn.execute(
                sa.select(
                    uploads.c.supplement,
                    uploads.c.content,
                    uploads.c.prepared["sha256"].astext.label("text_hash"),
                    uploads.c.prepared["text_revision_id"].astext.label("text_id"),
                ).where(
                    uploads.c.project_id == UUID(run["project_id"]),
                    uploads.c.id == UUID(pin["supplement_id"]),
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise AccountError("STORAGE_FILE_UNAVAILABLE", 410)
        item = row["supplement"]
        if (
            item["assigned_run_id"] != run["id"]
            or item["inclusion_status"] != "processing"
            or item["confirmed_revision"] != pin["confirmed_revision"]
            or item["processing_basis"] != pin["processing_basis"]
            or row["text_id"] != pin["processing_basis"]["text_revision_id"]
            or hashlib.sha256(row["content"]).hexdigest() != pin["document_digest"]
        ):
            raise AccountError("STATE_REVISION_CONFLICT", 412)
        try:
            text = prepare_txt_bytes(row["content"])
        except MaterialTextError:
            raise AccountError("STORAGE_FILE_UNAVAILABLE", 410) from None
        if hashlib.sha256(text.encode()).hexdigest() != row["text_hash"]:
            raise AccountError("STORAGE_FILE_UNAVAILABLE", 410)


def edit_analysis(run: Any, body: Any, actor: Any) -> Any:
    if (
        run["status"] != "waiting_user"
        or run.get("phase") not in {"analysis", "ingestion_preview"}
        or run.get("ingestion_confirmation")
        or set(body) != {"run_id", "candidate_id", "expected_revision", "analysis"}
    ):
        raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
    c = next((c for c in run["material_candidates"] if c["id"] == body["candidate_id"]), None)
    if not c:
        raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
    require_revision(c["revision"], body["expected_revision"])
    if c["state"] != "available":
        raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
    a = body["analysis"]
    if not isinstance(a, dict) or set(a) != {"important_summary", "relevance_points"}:
        raise AccountError("VALIDATION_FIELD_INVALID", 422)
    summary, points = a["important_summary"], a["relevance_points"]
    if (
        not isinstance(summary, str)
        or not summary.strip()
        or "\x00" in summary
        or len(summary) > 10000
        or not isinstance(points, list)
        or len(points) > 100
        or any(
            not isinstance(p, str) or not p.strip() or "\x00" in p or len(p) > 2000 for p in points
        )
    ):
        raise AccountError("VALIDATION_FIELD_INVALID", 422)
    source = next(
        p for p in run["frozen_supplements"] if p["supplement_id"] == c["source_supplement_id"]
    )
    processing = source["processing_basis"]
    confirmed = run["processing_confirmation"]["supplement_revisions"].get(
        c["source_supplement_id"]
    )
    if not processing["text_revision_id"] or confirmed != processing["processing_revision"]:
        raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
    basis = dict(
        analysis_revision=str(uuid4()),
        candidate_revision=c["revision"],
        processing_revision=processing["processing_revision"],
        processing_confirmation_revision=confirmed,
        text_revision_id=processing["text_revision_id"],
    )
    c.update(
        analysis=a,
        analysis_basis=basis,
        revision=str(uuid4()),
        analysis_confirmed_revision=None,
        modified_by=str(actor),
    )
    run.pop("analysis_confirmation", None)
    run["phase"] = "analysis"
    run["candidate_revision"] = run["candidate_version"]["revision"] = str(uuid4())
    run["waiting"]["revision"] = str(uuid4())
    return c


def ready(run: Any) -> bool:
    eligible = [c for c in run.get("material_candidates", []) if c["state"] == "available"]
    return (
        bool(eligible)
        and all(c["analysis"] for c in eligible)
        and not any(
            c["state"] in {"missing_title", "title_conflict"} for c in run["material_candidates"]
        )
    )
