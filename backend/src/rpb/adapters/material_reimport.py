"""Resolve successful, project-local material exclusions and the current membership."""

from typing import Any
from uuid import UUID

import sqlalchemy as sa

from rpb.adapters.knowledge_paper_tables import material_revisions, version_material_pins
from rpb.adapters.knowledge_tables import heads, versions
from rpb.adapters.run_tables import runs
from rpb.modules.account_config.application.ports import AccountError
from rpb.modules.construction.domain.material_identity import (
    STATIC_TEXT_MATERIAL_TYPES,
    normalized_material_title,
)


def active_materials(conn: Any, project: UUID) -> list[Any]:
    return conn.execute(
        sa.select(
            material_revisions.c.asset_id,
            material_revisions.c.content["title"].astext.label("title"),
            material_revisions.c.content["content_format"].astext.label("format"),
            material_revisions.c.content["source"]["supplement_id"].astext.label("supplement_id"),
        )
        .join(
            version_material_pins,
            sa.and_(
                version_material_pins.c.project_id == material_revisions.c.project_id,
                version_material_pins.c.material_revision_id == material_revisions.c.id,
            ),
        )
        .join(
            heads,
            sa.and_(
                heads.c.project_id == version_material_pins.c.project_id,
                heads.c.version_id == version_material_pins.c.version_id,
            ),
        )
        .where(material_revisions.c.project_id == project)
    ).all()


def removed_materials(conn: Any, project: UUID, active: list[Any]) -> dict[str, dict[str, str]]:
    active_ids = {str(row.asset_id) for row in active}
    retired = {}
    rows = conn.execute(
        sa.select(versions.c.id, versions.c.base_version_id, runs.c.payload["removal"]["revisions"])
        .join(
            runs,
            sa.and_(
                runs.c.project_id == versions.c.project_id, runs.c.id == versions.c.source_run_id
            ),
        )
        .where(
            versions.c.project_id == project,
            versions.c.sealed,
            runs.c.status == "succeeded",
            runs.c.payload["phase"].astext == "association_removal",
        )
        .order_by(versions.c.published_at.desc(), versions.c.id.desc())
    )
    for version, base, revisions in rows:
        for revision in revisions:
            asset = revision["target_id"]
            if (
                revision["target_kind"] == "material"
                and revision["inclusion_status"] == "published"
                and revision["published_version_id"] == str(version)
                and asset not in active_ids
            ):
                retired.setdefault(asset, (revision, version, base))
    if not retired:
        return {}
    bases = {(base, UUID(r["base_asset_revision"])) for r, _, base in retired.values()}
    published_revisions = {
        (row.version_id, row.id): row
        for row in conn.execute(
            sa.select(
                version_material_pins.c.version_id,
                material_revisions.c.id,
                material_revisions.c.asset_id,
                material_revisions.c.content["title"].astext.label("title"),
                material_revisions.c.content["content_format"].astext.label("format"),
            )
            .join(
                material_revisions,
                sa.and_(
                    material_revisions.c.project_id == version_material_pins.c.project_id,
                    material_revisions.c.id == version_material_pins.c.material_revision_id,
                ),
            )
            .where(
                version_material_pins.c.project_id == project,
                sa.tuple_(
                    version_material_pins.c.version_id, version_material_pins.c.material_revision_id
                ).in_(bases),
            )
        )
    }
    result = {}
    for asset, (removal, version, base) in retired.items():
        revision = published_revisions.get((base, UUID(removal["base_asset_revision"])))
        if (
            revision is not None
            and str(revision.asset_id) == asset
            and revision.format in STATIC_TEXT_MATERIAL_TYPES
        ):
            result[asset] = {
                "removal_id": removal["id"],
                "asset_id": asset,
                "asset_revision": str(revision.id),
                "removed_in_version_id": str(version),
                "title": revision.title,
            }
    return result


def reimport_target(item: Any, retired: Any) -> Any:
    explicit = item.get("reimport_asset_id")
    if explicit:
        if explicit not in retired:
            raise AccountError("STATE_CONFIRMATION_STALE", 409)
        return retired[explicit]
    key = normalized_material_title(item["title"] or "")
    matches = [r for r in retired.values() if key and normalized_material_title(r["title"]) == key]
    if len(matches) > 1:
        raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
    return matches[0] if matches else None
