"""Verify native Word table ranges against the immutable material revision."""

from typing import Any
from uuid import UUID

import sqlalchemy as sa

from rpb.adapters.knowledge_baseline_papers import content_digest
from rpb.adapters.knowledge_paper_tables import material_revisions, objects
from rpb.modules.account_config.application.ports import AccountError
from rpb.modules.construction.domain.material_identity import WORD_MATERIAL_TYPES
from rpb.modules.knowledge.domain.table_grid import CellSpan, TableGrid
from rpb.modules.knowledge.domain.table_manifest import TableManifest, freeze_manifest
from rpb.modules.knowledge.domain.table_review import TableReviewRequired, table_candidates
from rpb.modules.knowledge.domain.table_structure import TableBlock, TableRegion

WORD_TABLE_VERIFIER_REVISION = "native-word-ooxml-tables-v1"


def _manifest(
    content: dict[str, Any], text: str, *, text_id: str, text_digest: str, file_digest: str
) -> TableManifest:
    layout = content["word_table_layout"]
    if layout["complete"] is not True:
        raise ValueError("Word table structure could not be fully verified")
    tables = tuple(
        TableBlock(
            row["id"],
            row["start"],
            row["end"],
            text_digest,
            text_revision=text_id,
            regions=tuple(TableRegion(**p) for p in row["regions"]),
            grid=TableGrid(
                tuple(row["row_ids"]),
                row["column_count"],
                tuple(CellSpan(**cell) for cell in row["cells"]),
                (),
                tuple(tuple(slot) for slot in row["blank_slots"]),
            ),
        )
        for row in layout["tables"]
    )
    if any(
        not any(
            table.start <= candidate["start"] < candidate["end"] <= table.end for table in tables
        )
        for candidate in table_candidates(text)
    ):
        raise ValueError("Word has a caption outside verified native tables")
    result = TableManifest(file_digest, text_digest, text_id, WORD_TABLE_VERIFIER_REVISION, tables)
    freeze_manifest(text, result)
    return result


def resolve_word_tables(
    conn: Any, files: Any, project_id: UUID, materials: list[Any]
) -> tuple[dict[str, TableManifest], list[Any]]:
    """Use the seal from preparation; unverified tables cannot become prose."""
    pending = []
    remaining = []
    manifests = {}
    for material in materials:
        source = material["object"]
        revision = source["material_revision_id"]
        if revision is None:
            remaining.append(material)
            continue
        row = (
            conn.execute(
                sa.select(material_revisions.c.content, material_revisions.c.digest).where(
                    material_revisions.c.project_id == project_id,
                    material_revisions.c.id == revision,
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None or content_digest(row["content"]) != row["digest"]:
            raise AccountError("STORAGE_FILE_UNAVAILABLE", 410)
        content = row["content"]
        if content["content_format"] not in WORD_MATERIAL_TYPES:
            remaining.append(material)
            continue
        document = (
            conn.execute(
                sa.select(objects).where(
                    objects.c.project_id == project_id,
                    objects.c.kind == "file",
                    objects.c.material_revision_id == revision,
                )
            )
            .mappings()
            .one_or_none()
        )
        if document is None:
            raise AccountError("STORAGE_FILE_UNAVAILABLE", 410)
        try:
            raw = files.read(project_id, document["attempt_id"], document["id"], document["sha256"])
            if len(raw) != document["size_bytes"]:
                raise ValueError("Word original size mismatch")
        except OSError, ValueError:
            raise AccountError("STORAGE_FILE_UNAVAILABLE", 410) from None
        text_id = str(source["id"])
        try:
            manifest = _manifest(
                content,
                material["text"],
                text_id=text_id,
                text_digest=source["sha256"],
                file_digest=document["sha256"],
            )
        except KeyError, TypeError, ValueError:
            pending.append(
                dict(
                    asset_id=material["identity"]["asset_id"],
                    text_revision_id=text_id,
                    source_digest=source["sha256"],
                    reason="structure_not_verified",
                    candidates=table_candidates(material["text"]),
                )
            )
        else:
            if manifest.tables:
                manifests[text_id] = manifest
    if pending:
        raise TableReviewRequired(pending)
    return manifests, remaining
