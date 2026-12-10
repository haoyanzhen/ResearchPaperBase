"""Lifecycle state kept separately from immutable publication identities and pins."""

from typing import Any
from uuid import UUID

import sqlalchemy as sa

from rpb.modules.account_config.application.ports import AccountError

retention = sa.table(
    "knowledge_version_retention",
    sa.column("project_id", sa.Uuid),
    sa.column("version_id", sa.Uuid),
    sa.column("unprotected_since", sa.DateTime(timezone=True)),
    sa.column("retired_at", sa.DateTime(timezone=True)),
)
retired_files = sa.table(
    "knowledge_retired_files",
    sa.column("project_id", sa.Uuid),
    sa.column("object_id", sa.Uuid),
    sa.column("removed_at", sa.DateTime(timezone=True)),
)


def is_retired(project: Any, version: Any) -> Any:
    return sa.exists().where(
        retention.c.project_id == project,
        retention.c.version_id == version,
        retention.c.retired_at.is_not(None),
    )


def require_available(conn: Any, project: UUID, version: UUID) -> None:
    if conn.scalar(sa.select(is_retired(project, version))):
        raise AccountError("STORAGE_FILE_UNAVAILABLE", 410)
