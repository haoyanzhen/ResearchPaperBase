"""Latest published removal facts for inactive assets in the same Project."""

from typing import Any
from uuid import UUID

import sqlalchemy as sa

from rpb.adapters.knowledge_tables import versions
from rpb.adapters.run_tables import runs


def removed_associations(
    conn: Any, project: UUID, kind: str, active: set[str]
) -> dict[str, tuple[Any, UUID, UUID]]:
    retired: dict[str, tuple[Any, UUID, UUID]] = {}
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
                revision["target_kind"] == kind
                and revision["inclusion_status"] == "published"
                and revision["published_version_id"] == str(version)
                and asset not in active
            ):
                retired.setdefault(asset, (revision, version, base))
    return retired
