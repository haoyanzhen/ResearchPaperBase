"""Read the exact pinned published PDF under the caller's current Project lock."""

from typing import Any
from uuid import UUID

import sqlalchemy as sa

from rpb.adapters.knowledge_evidence import material, paper, version_record
from rpb.adapters.knowledge_paper_tables import object_lifecycle, objects, version_object_pins
from rpb.modules.account_config.application.ports import AccountError
from rpb.modules.construction.domain.material_identity import MATERIAL_MEDIA_TYPES


def read_file(
    conn: Any,
    files: Any,
    project: UUID,
    version: UUID,
    document: UUID,
    asset: UUID | None = None,
    asset_kind: str | None = None,
) -> tuple[dict[str, Any], bytes]:
    record = version_record(conn, project, version)
    obj = (
        conn.execute(
            sa.select(objects).where(
                objects.c.project_id == project, objects.c.id == document, objects.c.kind == "file"
            )
        )
        .mappings()
        .one_or_none()
    )
    if obj is None:
        raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
    is_material = obj["material_revision_id"] is not None
    if asset_kind is not None and asset_kind != ("material" if is_material else "paper"):
        raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
    collection, asset_field, revision_field = (
        ("materials", "asset_id", "asset_revision")
        if is_material
        else ("papers", "project_paper_id", "paper_revision_id")
    )
    member = next(
        (
            p
            for p in record["manifest"].get(collection, [])
            if p["objects"].get("file") == str(document)
        ),
        None,
    )
    if member is None:
        raise AccountError("VERSION_BINDING_MISMATCH", 409)
    if asset is not None and member[asset_field] != str(asset):
        raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
    item = (material if is_material else paper)(conn, project, version, UUID(member[asset_field]))
    pin = conn.scalar(
        sa.select(version_object_pins.c.object_id).where(
            version_object_pins.c.project_id == project,
            version_object_pins.c.version_id == version,
            version_object_pins.c.object_id == document,
        )
    )
    state = conn.scalar(
        sa.select(object_lifecycle.c.state).where(
            object_lifecycle.c.project_id == project, object_lifecycle.c.object_id == document
        )
    )
    try:
        if (
            files is None
            or pin is None
            or state != "ready"
            or str(obj["material_revision_id" if is_material else "paper_revision_id"])
            != member[revision_field]
            or record["ready_proof"]["object_digests"].get(str(document)) != obj["sha256"]
        ):
            raise ValueError("unavailable pinned file")
        data = files.read(project, obj["attempt_id"], document, obj["sha256"])
        if len(data) != obj["size_bytes"] or (not is_material and not data.startswith(b"%PDF-")):
            raise ValueError("invalid published file")
        if is_material:
            content_format = item["content_format"]
            filename = f"material-{document}.{content_format}"
            media_type = MATERIAL_MEDIA_TYPES[content_format]
            if media_type.startswith("text/"):
                media_type += "; charset=utf-8"
        else:
            filename, media_type = f"paper-{document}.pdf", "application/pdf"
    except OSError, ValueError, KeyError, TypeError:
        raise AccountError("STORAGE_FILE_UNAVAILABLE", 410) from None
    return {
        "asset_id": str(document),
        "knowledge_version_id": str(version),
        "filename": filename,
        "media_type": media_type,
        "size_bytes": len(data),
        "download_url": (
            f"/api/v1/projects/{project}/files/{document}/download?knowledge_version_id={version}"
        ),
    }, data
