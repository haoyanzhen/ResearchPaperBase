"""Bind a confirmed material analysis to the permitted upload and its immutable bytes."""

import hashlib
from typing import Any
from uuid import UUID, uuid5

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from rpb.adapters.knowledge_baseline_papers import content_digest
from rpb.adapters.knowledge_paper_stage import locked_build_run
from rpb.adapters.knowledge_paper_tables import material_revisions
from rpb.adapters.material_candidates import analysis_allowed
from rpb.adapters.material_derived_text import (
    DERIVED_MATERIAL_LOCATIONS,
    PUBLISHED_PAGE_PROOFS,
    verified_derived_material,
)
from rpb.adapters.material_text import MaterialTextError, prepare_material_text, prepare_notebook
from rpb.adapters.search_terms import allowed, classification, load
from rpb.adapters.txt_supplements import uploads
from rpb.modules.account_config.application.ports import AccountError
from rpb.modules.construction.domain.material_identity import WORD_MATERIAL_TYPES


def stage_material_inputs(
    conn: Any,
    store: Any,
    actor: UUID,
    project_id: UUID,
    run_id: UUID,
    attempt_id: UUID,
    candidate_id: UUID,
) -> tuple[dict, list]:
    project, run = locked_build_run(conn, store, actor, project_id, run_id, attempt_id)
    confirmation = run["ingestion_confirmation"]
    candidates = run.get("material_candidates", [])
    if (
        candidates != confirmation.get("material_candidate_snapshot")
        or run.get("frozen_supplements") != confirmation.get("frozen_supplements")
        or str(candidate_id) not in confirmation["preview"]["valid_materials"]
    ):
        raise AccountError("STATE_CONFIRMATION_STALE", 409)
    candidate = next((c for c in candidates if c["id"] == str(candidate_id)), None)
    if (
        not candidate
        or candidate["state"] != "available"
        or candidate["analysis_confirmed_revision"]
        != candidate["analysis_basis"]["analysis_revision"]
    ):
        raise AccountError("STATE_CONFIRMATION_STALE", 409)
    pin = next(
        p
        for p in run["frozen_supplements"]
        if p["supplement_id"] == candidate["source_supplement_id"]
    )
    basis = pin["processing_basis"]
    document = basis["document_asset_id"]
    state = load(conn, project)
    if (
        not allowed(state, actor, project, document)
        or not analysis_allowed(run, candidate, state, project, actor)
        or classification(state, project, document)["source"]["content_revision"]
        != pin["input_revision"]
    ):
        raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
    row = (
        conn.execute(
            sa.select(uploads.c.supplement, uploads.c.prepared, uploads.c.content).where(
                uploads.c.project_id == project_id, uploads.c.id == UUID(pin["supplement_id"])
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise AccountError("STORAGE_FILE_UNAVAILABLE", 410)
    upload = row["supplement"]
    raw = bytes(row["content"])
    prepared = row["prepared"]
    if not prepared or hashlib.sha256(raw).hexdigest() != pin["document_digest"]:
        raise AccountError("STORAGE_FILE_UNAVAILABLE", 410)
    locations = None
    content_format = pin["content_format"]
    try:
        notebook = prepare_notebook(raw) if content_format == "ipynb" else None
        if content_format in DERIVED_MATERIAL_LOCATIONS:
            text, locations = verified_derived_material(
                prepared, basis, pin["document_digest"], content_format
            )
        elif notebook is not None:
            text = notebook.text
        else:
            text = prepare_material_text(raw, content_format)
    except MaterialTextError:
        raise AccountError("STORAGE_FILE_UNAVAILABLE", 410) from None
    digest = hashlib.sha256(text.encode()).hexdigest()
    if (
        upload["assigned_run_id"] != str(run_id)
        or upload["inclusion_status"] != "processing"
        or upload["confirmed_revision"] != pin["confirmed_revision"]
        or upload.get("confirmed_reimport") != pin.get("reimport")
        or upload["processing_basis"] != basis
        or upload["content_format"] != pin["content_format"]
        or prepared["text_revision_id"] != basis["text_revision_id"]
        or prepared["text"] != text
        or prepared["sha256"] != digest
        or (notebook is not None and prepared.get("notebook_spans") != notebook.spans)
    ):
        raise AccountError("STORAGE_FILE_UNAVAILABLE", 410)
    reimport = pin.get("reimport")
    asset = (
        UUID(reimport["asset_id"])
        if reimport
        else uuid5(project_id, "material:" + str(candidate_id))
    )
    revision = UUID(candidate["analysis_confirmed_revision"])
    content = {
        "title": pin["title"],
        "content_format": pin["content_format"],
        "analysis": candidate["analysis"],
        "processing": {
            **pin["processing"],
            "participates_in_knowledge": True,
            "text_digest": digest,
        },
        "source": upload["source"],
        "analysis_basis": candidate["analysis_basis"],
        **({"reimport": reimport} if reimport else {}),
    }
    if notebook is not None:
        content["notebook_spans"] = notebook.spans
    if content_format in WORD_MATERIAL_TYPES:
        content["word_table_layout"] = prepared["word_layout"]
    if content_format in PUBLISHED_PAGE_PROOFS:
        digest_key, _ = PUBLISHED_PAGE_PROOFS[content_format]
        content[digest_key] = content_digest(locations)
    lineage = run.get("analysis_lineage", {}).get(candidate["analysis_confirmed_revision"])
    if lineage and lineage.get("dependencies"):
        content["analysis_lineage"] = lineage
    values = dict(
        id=revision,
        project_id=project_id,
        run_id=run_id,
        candidate_id=candidate_id,
        asset_id=asset,
        content=content,
        digest=content_digest(content),
    )
    conn.execute(insert(material_revisions).values(**values).on_conflict_do_nothing())
    stored = (
        conn.execute(
            sa.select(material_revisions).where(
                material_revisions.c.project_id == project_id, material_revisions.c.id == revision
            )
        )
        .mappings()
        .one_or_none()
    )
    if stored != values:
        raise AccountError("STATE_REVISION_CONFLICT", 409)
    deps = {"source_ids": [document], "source_revisions": {document: pin["input_revision"]}}
    text_range = [dict(start_offset=0, end_offset=len(text), page=None)]
    inputs = [
        dict(
            kind="text",
            source_revision_id=basis["text_revision_id"],
            data=text.encode(),
            locators=locations if locations is not None else text_range,
            dependencies=deps,
        ),
        dict(
            kind="file",
            source_revision_id=basis["file_revision"],
            data=raw,
            locators=[],
            dependencies=deps,
        ),
    ]
    return {"asset_id": str(asset), "material_revision_id": str(revision)}, inputs


def build_candidate(conn, store, actor, project_id, run_id, attempt_id, run, candidate_id):
    """Return the asset, revision and candidate metadata used by both index builders."""
    if candidate_id in run["ingestion_confirmation"]["preview"].get("valid_materials", []):
        identity, inputs = stage_material_inputs(
            conn, store, actor, project_id, run_id, attempt_id, UUID(candidate_id)
        )
        candidate = next(c for c in run["material_candidates"] if c["id"] == candidate_id)
        return (
            identity["asset_id"],
            identity["material_revision_id"],
            {
                **candidate,
                "metadata": {"title": candidate["title"]},
                "metadata_source_id": inputs[0]["dependencies"]["source_ids"][0],
                "processing": {
                    "text_source_kind": "material_text",
                    "text_digest": hashlib.sha256(inputs[0]["data"]).hexdigest(),
                },
            },
        )
    from rpb.adapters.knowledge_paper_stage import stage_paper

    identity = stage_paper(conn, store, actor, project_id, run_id, attempt_id, UUID(candidate_id))
    return (
        identity["project_paper_id"],
        identity["paper_revision_id"],
        next(c for c in run["candidates"] if c["id"] == candidate_id),
    )
