"""Resolve graph source identities from sealed embedding-child associations."""

import hashlib
import json
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

import sqlalchemy as sa

from rpb.adapters.knowledge_build_tables import chunks
from rpb.adapters.knowledge_paper_tables import material_revisions, objects
from rpb.adapters.knowledge_table_storage import read_table_manifest, table_manifests
from rpb.adapters.knowledge_word_table_source import WORD_TABLE_VERIFIER_REVISION
from rpb.adapters.tagged_pdf_tables import REVISION as TAGGED_PDF_VERIFIER_REVISION
from rpb.modules.account_config.application.ports import AccountError
from rpb.modules.construction.domain.material_identity import WORD_MATERIAL_TYPES
from rpb.modules.knowledge.domain.table_grid import fragment_references
from rpb.modules.knowledge.domain.table_notes import table_evidence_ranges


def graph_source_ids(conn: Any, project_id: UUID, vector_ids: set[UUID]) -> set[UUID]:
    rows = list(
        conn.execute(
            sa.select(chunks.c.id, chunks.c.table_structure).where(
                chunks.c.project_id == project_id, chunks.c.id.in_(vector_ids)
            )
        ).mappings()
    )
    if len(rows) != len(vector_ids):
        raise AccountError("STORAGE_FILE_UNAVAILABLE", 410)
    result = set()
    try:
        for row in rows:
            structure = row["table_structure"]
            if structure is None or structure["role"] == "prose":
                result.add(row["id"])
            elif structure["role"] == "vector_child":
                sources = structure["graph_source_ids"]
                if type(sources) is not list or not sources or len(sources) != len(set(sources)):
                    raise ValueError("invalid source range set")
                result.update(UUID(value) for value in sources)
            else:
                raise ValueError("graph-only source cannot be an embedding member")
    except KeyError, ValueError, TypeError, AttributeError:
        raise AccountError("STORAGE_FILE_UNAVAILABLE", 410) from None
    return result


def source_context(
    conn: Any,
    project_id: UUID,
    row: Any,
    text: str,
    verifier_revision: str,
    *,
    cache: dict | None = None,
) -> tuple[Any, dict]:
    """Rebuild source ranges from the frozen record, never from model metadata."""
    binding = row["table_structure"]
    if not binding:
        return None, {}
    cache = {} if cache is None else cache
    try:
        document = sa.select(objects.c.sha256).where(
            objects.c.project_id == project_id, objects.c.kind == "file"
        )
        if row["source_kind"] == "material_text":
            material_query = (
                document.add_columns(material_revisions.c.content["content_format"].astext)
                .join(
                    material_revisions,
                    sa.and_(
                        material_revisions.c.project_id == objects.c.project_id,
                        material_revisions.c.id == objects.c.material_revision_id,
                    ),
                )
                .where(
                    objects.c.material_revision_id == row["asset_revision"],
                )
            )
            original = conn.execute(material_query).one_or_none()
            if original is None:
                raise ValueError("table material original unavailable")
            original_digest, content_format = original
            if content_format in WORD_MATERIAL_TYPES:
                verifier_revision = WORD_TABLE_VERIFIER_REVISION
            elif content_format != "pdf" or verifier_revision != TAGGED_PDF_VERIFIER_REVISION:
                raise ValueError("unsupported material table verifier")
        else:
            document = document.where(objects.c.paper_revision_id == row["asset_revision"])
            original_digest = conn.scalar(document)
        cache_key = (
            project_id,
            row["text_revision_id"],
            row["asset_revision"],
            binding["manifest_digest"],
            verifier_revision,
            hashlib.sha256(text.encode()).hexdigest(),
        )
        cache_key += (original_digest,)
        if cache_key not in cache:
            cache[cache_key] = read_table_manifest(
                conn,
                project_id,
                binding["manifest_digest"],
                row["text_revision_id"],
                text,
                pdf_digest=original_digest,
                verifier_revision=verifier_revision,
            )
        manifest = cache[cache_key]
        if binding["role"] == "prose":
            if any(
                row["start_offset"] < end and start < row["end_offset"]
                for t in manifest.tables
                for start, end in [(t.start, t.end), *[(n.start, n.end) for n in t.notes]]
            ):
                raise ValueError("prose overlaps a protected table range")
            return manifest, {}
        table = next(t for t in manifest.tables if t.id == binding["table_id"])
        range_key = (*cache_key, table.id)
        if range_key not in cache:
            cache[range_key] = table_evidence_ranges(
                text, table, text_revision=manifest.text_revision
            )
        ranges = cache[range_key]
        expected_ids = [
            str(
                uuid5(
                    NAMESPACE_URL,
                    f"rpb/table-source/{project_id}/{binding['manifest_digest']}/{table.id}/{p.structure_id}",
                )
            )
            for p in ranges
        ]
        if binding["graph_source_ids"] != expected_ids:
            raise ValueError("table source identity set differs from frozen manifest")
        if binding["role"] == "vector_child":
            identities = {table.id, *[r.id for r in table.regions], *[n.id for n in table.notes]}
            if binding["structure_id"] not in identities or not any(
                p.start <= row["start_offset"] < row["end_offset"] <= p.end for p in ranges
            ):
                raise ValueError("vector child escapes logical source ranges")
            owner = next(
                r for r in [table, *table.regions, *table.notes] if r.id == binding["structure_id"]
            )
            left, right = row["start_offset"], row["end_offset"]
            if (
                max(left, owner.start) >= min(right, owner.end)
                or text[left : min(right, owner.start)].strip()
                or text[max(left, owner.end) : right].strip()
            ):
                raise ValueError("vector child is not owned by its declared structure")
            is_note = any(
                n.start <= row["start_offset"] < row["end_offset"] <= n.end for n in table.notes
            )
            headers, shared = (
                ((), ())
                if is_note
                else fragment_references(table, row["start_offset"], row["end_offset"])
            )
            if (
                binding["header_ids"] != list(headers)
                or binding["shared_cell_ids"] != list(shared)
                or binding["note_ids"] != [n.id for n in table.notes]
            ):
                raise ValueError("vector child references differ from frozen table")
            return manifest, {}
        current = next(p for p in ranges if p.structure_id == binding["structure_id"])
        if binding["role"] != "graph_source" or (current.start, current.end) != (
            row["start_offset"],
            row["end_offset"],
        ):
            raise ValueError("logical graph source differs from frozen range")
        scopes = {current.structure_id: (0, current.end - current.start)}
        if current.kind == "table":
            scopes.update(
                {r.id: (r.start - current.start, r.end - current.start) for r in table.regions}
            )
        return manifest, dict(
            table_id=table.id,
            structure_scopes=scopes,
            associated_ranges=[
                dict(
                    structure_id=p.structure_id, kind=p.kind, start=p.start, end=p.end, text=p.text
                )
                for p in ranges
                if p.structure_id != current.structure_id
            ],
        )
    except ValueError, KeyError, TypeError, StopIteration:
        raise AccountError("STORAGE_FILE_UNAVAILABLE", 410) from None


def sealed_structure_scopes(conn: Any, project_id: UUID, row: Any) -> dict:
    """Derive replay scopes from the content-addressed source, never the LLM report."""
    binding = row["table_structure"]
    if not binding or binding["role"] != "graph_source":
        raise ValueError("structured report requires logical graph source")
    body = conn.scalar(
        sa.select(table_manifests.c.body).where(
            table_manifests.c.project_id == project_id,
            table_manifests.c.digest == binding["manifest_digest"],
            table_manifests.c.text_revision_id == row["text_revision_id"],
        )
    )
    raw = json.dumps(
        body, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()
    if hashlib.sha256(raw).hexdigest() != binding["manifest_digest"]:
        raise ValueError("manifest content differs from sealed digest")
    table = next(t for t in body["tables"] if t["id"] == binding["table_id"])
    current = next(t for t in [table, *table["notes"]] if t["id"] == binding["structure_id"])
    if (current["start"], current["end"]) != (row["start_offset"], row["end_offset"]):
        raise ValueError("structured source range mismatch")
    start, end = current["start"], current["end"]
    scopes = {current["id"]: (0, end - start)}
    if current is table:
        scopes.update({r["id"]: (r["start"] - start, r["end"] - start) for r in table["regions"]})
    return scopes
