"""Project-local Construction material candidates derived from immutable input pins."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4, uuid5

import sqlalchemy as sa

from rpb.adapters.txt_supplements import uploads
from rpb.modules.account_config.application.ports import AccountError
from rpb.modules.construction.domain.material_identity import (
    material_format_group,
    normalized_material_title,
)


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
        group = material_format_group(pin["content_format"])
        groups.setdefault((group, key, None if key else source), []).append(pin)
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


def primary_pin(run: Any, candidate: Any) -> Any:
    if candidate["state"] != "available":
        raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
    source = next(
        (
            p
            for p in run["frozen_supplements"]
            if p["supplement_id"] == candidate["source_supplement_id"]
        ),
        None,
    )
    if not source:
        raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
    return source


def confirmed_basis(run: Any, candidate: Any) -> Any:
    source = primary_pin(run, candidate)
    processing = source["processing_basis"]
    confirmed = (
        (run.get("processing_confirmation") or {})
        .get("supplement_revisions", {})
        .get(source["supplement_id"])
    )
    if not processing["text_revision_id"] or confirmed != processing["processing_revision"]:
        raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
    return processing


def read_primary_text(conn: Any, run: Any, pin: Any) -> str:
    """Reverify the assigned upload and return the exact frozen decoded text."""
    import hashlib

    from rpb.adapters.material_derived_text import (
        DERIVED_MATERIAL_LOCATIONS,
        verified_derived_material,
    )
    from rpb.adapters.material_text import MaterialTextError, prepare_material_text

    row = (
        conn.execute(
            sa.select(uploads.c.supplement, uploads.c.content, uploads.c.prepared).where(
                uploads.c.project_id == UUID(run["project_id"]),
                uploads.c.id == UUID(pin["supplement_id"]),
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None or not row["prepared"]:
        raise AccountError("STORAGE_FILE_UNAVAILABLE", 410)
    item, prepared = row["supplement"], row["prepared"]
    if (
        item["assigned_run_id"] != run["id"]
        or item["inclusion_status"] != "processing"
        or item["confirmed_revision"] != pin["confirmed_revision"]
        or item["processing_basis"] != pin["processing_basis"]
        or item["content_format"] != pin["content_format"]
        or prepared["text_revision_id"] != pin["processing_basis"]["text_revision_id"]
        or hashlib.sha256(row["content"]).hexdigest() != pin["document_digest"]
    ):
        raise AccountError("STATE_REVISION_CONFLICT", 412)
    content_format = pin["content_format"]
    if content_format in DERIVED_MATERIAL_LOCATIONS:
        return verified_derived_material(
            prepared, pin["processing_basis"], pin["document_digest"], content_format
        )[0]
    try:
        text = prepare_material_text(row["content"], content_format)
    except MaterialTextError:
        raise AccountError("STORAGE_FILE_UNAVAILABLE", 410) from None
    if prepared["text"] != text or hashlib.sha256(text.encode()).hexdigest() != prepared["sha256"]:
        raise AccountError("STORAGE_FILE_UNAVAILABLE", 410)
    return text


def verify_primary_sources(conn: Any, run: Any) -> None:
    for candidate in run["material_candidates"]:
        if candidate["state"] == "available":
            read_primary_text(conn, run, primary_pin(run, candidate))


def save_analysis(run: Any, c: Any, value: Any, actor: str, source: str, revision: str) -> None:
    processing = confirmed_basis(run, c)
    basis = dict(
        analysis_revision=revision,
        candidate_revision=c["revision"],
        processing_revision=processing["processing_revision"],
        processing_confirmation_revision=processing["processing_revision"],
        text_revision_id=processing["text_revision_id"],
    )
    c.update(
        analysis=value,
        analysis_state=source,
        analysis_error=None,
        analysis_basis=basis,
        revision=str(uuid4()),
        analysis_confirmed_revision=None,
        modified_by=actor,
        analysis_modified_by=actor,
        analysis_modified_at=datetime.now(UTC).isoformat().replace("+00:00", "Z"),
    )
    run.pop("analysis_confirmation", None)
    run["phase"] = "analysis"
    run["candidate_revision"] = run["candidate_version"]["revision"] = str(uuid4())
    run["waiting"]["revision"] = str(uuid4())


def ready(run: Any, *, allow_empty: bool = False) -> bool:
    eligible = [c for c in run.get("material_candidates", []) if c["state"] == "available"]
    return (
        (bool(eligible) or allow_empty)
        and all(c["analysis"] for c in eligible)
        and not any(
            c["state"] in {"missing_title", "title_conflict"} for c in run["material_candidates"]
        )
    )


def analysis_allowed(run: Any, candidate: Any, state: Any, project: Any, actor: Any) -> bool:
    from rpb.adapters.analysis_lineage import currently_usable

    revision = candidate["analysis_basis"]["analysis_revision"]
    record = run.get("analysis_lineage", {}).get(revision, {})
    if record.get("dependencies") or candidate.get("analysis_state") in {
        "agent_draft",
        "confirmed",
    }:
        return currently_usable(run, candidate, state, project, actor)
    return True
