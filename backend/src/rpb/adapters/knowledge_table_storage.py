"""Project-scoped immutable structure records for construction-owned artifacts.

The caller must hold the construction write fence and have verified the source.
This adapter binds and rechecks storage; it cannot authorize a source candidate.
"""

from typing import Any
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, insert

from rpb.adapters.knowledge_paper_tables import objects
from rpb.adapters.knowledge_tables import metadata
from rpb.modules.knowledge.domain.table_manifest import (
    TableManifest,
    freeze_manifest,
    restore_manifest,
)


def _source_binding(
    conn: Any, project_id: UUID, text_revision_id: UUID, text: str, manifest: TableManifest
) -> None:
    obj = (
        conn.execute(
            sa.select(objects).where(
                objects.c.project_id == project_id,
                objects.c.id == text_revision_id,
                objects.c.kind == "text",
            )
        )
        .mappings()
        .one_or_none()
    )
    if (
        obj is None
        or obj["sha256"] != manifest.text_digest
        or obj["size_bytes"] != len(text.encode())
    ):
        raise ValueError("table manifest stored text source mismatch")
    revision_match = (
        objects.c.material_revision_id == obj["material_revision_id"]
        if obj["material_revision_id"] is not None
        else objects.c.paper_revision_id == obj["paper_revision_id"]
    )
    document = conn.scalar(
        sa.select(objects.c.id).where(
            objects.c.project_id == project_id,
            revision_match,
            objects.c.kind == "file",
            objects.c.sha256 == manifest.pdf_digest,
        )
    )
    if document is None:
        raise ValueError("table manifest stored original source mismatch")


table_manifests = sa.Table(
    "knowledge_table_manifests",
    metadata,
    sa.Column(
        "project_id", sa.Uuid, sa.ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    ),
    sa.Column("digest", sa.Text, primary_key=True),
    sa.Column("run_id", sa.Uuid, nullable=False),
    sa.Column("text_revision_id", sa.Uuid, nullable=False),
    sa.Column("body", JSONB, nullable=False),
    sa.ForeignKeyConstraint(
        ["project_id", "run_id"], ["construction_runs.project_id", "construction_runs.id"]
    ),
    sa.ForeignKeyConstraint(
        ["project_id", "text_revision_id"],
        ["knowledge_paper_objects.project_id", "knowledge_paper_objects.id"],
        ondelete="CASCADE",
    ),
)


def store_table_manifest(
    conn: Any,
    project_id: UUID,
    run_id: UUID,
    text_revision_id: UUID,
    text: str,
    manifest: TableManifest,
) -> str:
    if manifest.text_revision != str(text_revision_id):
        raise ValueError("table manifest text object mismatch")
    body, digest = freeze_manifest(text, manifest)
    _source_binding(conn, project_id, text_revision_id, text, manifest)
    values = dict(
        project_id=project_id,
        digest=digest,
        run_id=run_id,
        text_revision_id=text_revision_id,
        body=body,
    )
    conn.execute(insert(table_manifests).values(**values).on_conflict_do_nothing())
    row = (
        conn.execute(
            sa.select(table_manifests).where(
                table_manifests.c.project_id == project_id, table_manifests.c.digest == digest
            )
        )
        .mappings()
        .one()
    )
    # A prior immutable manifest may be retained by a later run for the same
    # exact text object. Its originating run must never be silently overwritten.
    if row["body"] != body or row["text_revision_id"] != text_revision_id:
        raise ValueError("table manifest storage conflict")
    return digest


def read_table_manifest(
    conn: Any,
    project_id: UUID,
    digest: str,
    text_revision_id: UUID,
    text: str,
    *,
    pdf_digest: str,
    verifier_revision: str,
) -> TableManifest:
    row = (
        conn.execute(
            sa.select(table_manifests).where(
                table_manifests.c.project_id == project_id,
                table_manifests.c.digest == digest,
                table_manifests.c.text_revision_id == text_revision_id,
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ValueError("table manifest unavailable in this project/text revision")
    manifest = restore_manifest(
        text,
        row["body"],
        digest,
        pdf_digest=pdf_digest,
        text_revision=str(text_revision_id),
        verifier_revision=verifier_revision,
    )
    _source_binding(conn, project_id, text_revision_id, text, manifest)
    return manifest
