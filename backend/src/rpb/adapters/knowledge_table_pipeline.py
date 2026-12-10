"""Resolve a host-installed source under the existing construction read fence."""

from typing import Any
from uuid import UUID

import sqlalchemy as sa

from rpb.adapters.knowledge_object_stage import require_build_protection
from rpb.adapters.knowledge_paper_tables import objects, version_object_pins
from rpb.modules.knowledge.domain.table_manifest import TableManifest, freeze_manifest
from rpb.modules.knowledge.domain.table_review import TableReviewRequired, table_candidates


def resolve_build_tables(
    store: Any,
    files: Any,
    project_id: UUID,
    run_id: UUID,
    attempt_id: UUID,
    run: dict[str, Any],
    materials: list[dict[str, Any]],
    permit: Any,
    source: Any,
) -> dict[str, TableManifest]:
    manifests = {}
    pending = []
    revision = source.revision
    for material in materials:
        identity = material["identity"]
        text_object = material["object"]
        manifest = None
        with permit():
            with store.account.engine.connect() as conn:
                obj = (
                    conn.execute(
                        sa.select(objects).where(
                            objects.c.project_id == project_id,
                            objects.c.paper_revision_id == UUID(identity["asset_revision"]),
                            objects.c.kind == "file",
                        )
                    )
                    .mappings()
                    .one_or_none()
                )
                if obj is not None:
                    if obj["attempt_id"] == attempt_id:
                        require_build_protection(
                            conn,
                            project_id,
                            obj["id"],
                            run_id,
                            attempt_id,
                            run["slot_epoch"],
                            run["lease_until"],
                        )
                    else:
                        base = run["input_snapshot"]["base_knowledge_version_id"]
                        pin = conn.scalar(
                            sa.select(version_object_pins.c.object_id).where(
                                version_object_pins.c.project_id == project_id,
                                version_object_pins.c.version_id == UUID(base)
                                if base
                                else sa.false(),
                                version_object_pins.c.object_id == obj["id"],
                            )
                        )
                        if pin is None:
                            raise ValueError("retained table PDF is not pinned by the base version")
                    raw = files.read(project_id, obj["attempt_id"], obj["id"], obj["sha256"])
                    if len(raw) != obj["size_bytes"]:
                        raise ValueError("table source size mismatch")
                    manifest = source.resolve(
                        raw, material["text"], text_revision=str(text_object["id"])
                    )
                    if manifest is not None:
                        if (
                            not isinstance(manifest, TableManifest)
                            or manifest.pdf_digest != obj["sha256"]
                            or manifest.text_digest != text_object["sha256"]
                            or manifest.text_revision != str(text_object["id"])
                            or manifest.verifier_revision != revision
                        ):
                            raise ValueError("table source returned mismatched identity")
                        freeze_manifest(material["text"], manifest)
        with permit():
            if source.revision != revision:
                raise ValueError("table source revision changed in flight")
        if manifest is None:
            pending.append(
                dict(
                    asset_id=identity["asset_id"],
                    text_revision_id=str(text_object["id"]),
                    source_digest=text_object["sha256"],
                    reason="structure_not_verified",
                    candidates=table_candidates(material["text"]),
                )
            )
        else:
            manifests[str(text_object["id"])] = manifest
    if pending:
        raise TableReviewRequired(pending)
    return manifests
