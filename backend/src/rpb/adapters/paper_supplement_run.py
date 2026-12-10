"""Freeze confirmed paper inputs and reuse the ordinary paper candidate pipeline."""

import copy
import hashlib
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import sqlalchemy as sa

from rpb.adapters import paper_deduplication as dedup
from rpb.adapters import paper_screening as screening
from rpb.adapters.llm import require_revision
from rpb.adapters.paper_supplement_metadata import normalize_source
from rpb.adapters.search_terms import now
from rpb.adapters.txt_supplements import selected_rows, uploads
from rpb.modules.account_config.application.ports import AccountError


def claim(conn: Any, run: Any, row: Any) -> None:
    item = dict(
        row["supplement"],
        inclusion_status="processing",
        assigned_run_id=run["id"],
        revision=str(uuid4()),
        updated_at=now(),
    )
    conn.execute(uploads.update().where(uploads.c.id == row["id"]).values(supplement=item))
    run.setdefault("paper_supplement_ids", []).append(item["id"])


def upload_ref(item: Any, digest: str) -> dict[str, str] | None:
    if item["document_refs"]:
        return {
            "id": item["id"],
            "document_id": item["document_refs"][0],
            "input_revision": item["input_revision"],
            "digest": digest,
        }
    return None


def initialize(conn: Any, run: Any, state: Any, rows: list[Any]) -> None:
    from rpb.adapters.knowledge_baseline_papers import baseline_papers
    from rpb.adapters.paper_reimport import annotate

    run["paper_inputs"] = {}
    run["paper_uploads"] = {}
    for row in rows:
        item = row["supplement"]
        identity = str(uuid4())
        run["paper_inputs"][identity] = item["id"]
        run["candidates"].append(
            {
                "id": identity,
                "revision": str(uuid4()),
                "kind": "paper",
                "metadata": copy.deepcopy(item["metadata"]),
                "source": copy.deepcopy(item["source"]),
                "screening": {
                    "score": None,
                    "score_scale": None,
                    "valid": None,
                    "threshold_source": None,
                    "reason": None,
                },
            }
        )
        ref = upload_ref(item, row["digest"])
        if ref:
            run["paper_uploads"][identity] = ref
        claim(conn, run, row)
    dedup.initialize(run, baseline_papers(conn, run))
    annotate(conn, run)
    screening.register_sources(run, state)


def recovery_candidate(run: Any, body: Any) -> Any:
    screening.writable(run)
    candidate = next((c for c in run["candidates"] if c["id"] == body["candidate_id"]), None)
    if candidate is None:
        raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
    require_revision(candidate["revision"], body["expected_revision"])
    if (
        run["phase"] not in {"processing", "analysis", "ingestion_preview"}
        or candidate["deduplication"]["state"] != "distinct"
        or candidate.get("processing_stale")
        or candidate.get("processing", {}).get("status")
        not in {"failed", "unsupported", "degraded"}
    ):
        raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
    return candidate


def canonical_id(field: str, value: str) -> str:
    try:
        return normalize_source({"type": field, "value": value})[1]
    except AccountError:
        return value.strip().lower()


def replace(conn: Any, run: Any, state: Any, body: Any) -> Any:
    if set(body) != {
        "run_id",
        "candidate_id",
        "expected_revision",
        "supplement_id",
        "supplement_confirmed_revision",
    }:
        raise AccountError("VALIDATION_FIELD_INVALID", 422)
    try:
        supplement_id = str(UUID(body["supplement_id"]))
        confirmation = str(UUID(body["supplement_confirmed_revision"]))
    except ValueError, TypeError, AttributeError:
        raise AccountError("VALIDATION_FIELD_INVALID", 422) from None
    candidate = recovery_candidate(run, body)
    row = selected_rows(conn, UUID(run["project_id"]), [supplement_id], [confirmation])[0]
    item = row["supplement"]
    if item["kind"] != "paper" or not item["document_refs"]:
        raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
    if dedup.title_key(candidate) != dedup.title_key(item):
        raise AccountError(
            "STATE_OPERATION_NOT_ALLOWED",
            409,
            details={
                "reason": "replacement_title_mismatch",
                "message": "替换 PDF 的已确认标题与当前论文不一致。",
            },
        )
    for field in ("doi", "arxiv_id"):
        before, after = candidate["metadata"].get(field), item["metadata"].get(field)
        if before and after and canonical_id(field, before) != canonical_id(field, after):
            raise AccountError(
                "STATE_OPERATION_NOT_ALLOWED",
                409,
                details={
                    "reason": "replacement_identifier_mismatch",
                    "message": "替换 PDF 的标识与当前论文冲突。",
                },
            )
    claim(conn, run, row)
    source = {
        "id": supplement_id,
        "revision": confirmation,
        "source": copy.deepcopy(item["source"]),
        "metadata": {"url": None, "abstract": None},
    }
    run.setdefault("paper_uploads", {})[supplement_id] = upload_ref(item, row["digest"])
    run.setdefault("paper_replacements", {})[candidate["id"]] = source
    candidate["replacement_supplement_id"] = supplement_id
    candidate["revision"] = str(uuid4())
    # Keep the original source so any fallback still identifies where its abstract came from.
    screening.bump(run, {candidate["id"]})
    screening.register_source(run, state, source)
    return candidate


def processing_sources(conn: Any, run: Any, sources: list[Any]) -> list[Any]:
    result = []
    for source in sources:
        ref = run.get("paper_uploads", {}).get(source["id"])
        if not ref:
            result.append(source)
            continue
        raw = conn.scalar(
            sa.select(uploads.c.content).where(
                uploads.c.project_id == UUID(run["project_id"]),
                uploads.c.id == UUID(ref["id"]),
                uploads.c.supplement["assigned_run_id"].astext == run["id"],
                uploads.c.supplement["input_revision"].astext == ref["input_revision"],
                uploads.c.supplement["document_refs"][0].astext == ref["document_id"],
            )
        )
        if raw is None or hashlib.sha256(raw).hexdigest() != ref["digest"]:
            raise AccountError("STORAGE_FILE_UNAVAILABLE", 410)
        result.append(dict(source, uploaded_pdf=bytes(raw)))
    return result


def finalize(conn: Any, run: Any) -> None:
    selected = set(
        (run.get("ingestion_confirmation") or {}).get("preview", {}).get("valid_papers", [])
    )
    version = run.get("published_knowledge_version_id")
    selected_sources = {
        candidate.get("processing", {}).get("selected_source_id")
        for candidate in run["candidates"]
        if candidate["id"] in selected
    }
    dispositions = {
        sid: "published" for sid in selected_sources & set(run.get("paper_uploads", {}))
    }
    for candidate in run["candidates"]:
        identity = candidate["id"]
        source = candidate.get("source", {}).get("supplement_id")
        primary = run.get("paper_inputs", {}).get(identity)
        decision = candidate.get("deduplication", {})
        selected_as_text = identity in selected_sources
        if identity in selected or selected_as_text:
            if primary:
                dispositions[primary] = "published"
            if source and selected_as_text:
                dispositions[source] = "published"
        elif primary and (
            decision.get("matched_candidate_id") in selected
            or decision.get("state") == "match_existing"
        ):
            dispositions[primary] = "duplicate"
    for identity in run.get("paper_supplement_ids", []):
        match = (
            uploads.c.project_id == UUID(run["project_id"]),
            uploads.c.id == UUID(identity),
            uploads.c.supplement["assigned_run_id"].astext == run["id"],
        )
        item = conn.scalar(sa.select(uploads.c.supplement).where(*match))
        if item is None:
            raise AccountError("STATE_REVISION_CONFLICT", 412)
        status = dispositions.get(identity, "pending") if version else "pending"
        item = dict(
            item,
            inclusion_status=status,
            assigned_run_id=None if status == "pending" else run["id"],
            published_version_id=version if status == "published" else None,
            revision=str(uuid4()),
            updated_at=datetime.now(UTC).isoformat(),
        )
        conn.execute(uploads.update().where(*match).values(supplement=item))
