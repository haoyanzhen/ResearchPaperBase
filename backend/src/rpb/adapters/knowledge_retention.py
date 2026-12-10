"""Project-scoped version retention command and retryable published-artifact cleanup."""

import argparse
import json
import os
from calendar import monthrange
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection, Engine

from rpb.adapters.auth import ACCOUNT_GOVERNANCE_LOCK
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.knowledge_build_tables import (
    chunks,
    embeddings,
    graph_edges,
    graph_extractions,
    graph_labels,
    graph_nodes,
    graph_supports,
    publication_events,
    vector_members,
)
from rpb.adapters.knowledge_evidence_tables import evidence
from rpb.adapters.knowledge_paper_tables import (
    object_build_pins,
    object_lifecycle,
    objects,
    version_object_pins,
)
from rpb.adapters.knowledge_retention_tables import is_retired, retention, retired_files
from rpb.adapters.knowledge_table_storage import table_manifests
from rpb.adapters.knowledge_tables import heads, versions
from rpb.adapters.project import projects
from rpb.adapters.research_turn_tables import turns
from rpb.adapters.review_tables import tasks
from rpb.adapters.run_tables import runs

DEFAULT_MONTHS = 1
DEFAULT_CAPACITY = 5


def expiration(start: datetime, months: int) -> datetime:
    year, month = divmod(12 * start.year + start.month - 1 + months, 12)
    return start.replace(
        year=year, month=month + 1, day=min(start.day, monthrange(year, month + 1)[1])
    )


def lock_project(conn: Connection, project: UUID) -> None:
    conn.execute(sa.text("SELECT pg_advisory_xact_lock(:key)"), {"key": ACCOUNT_GOVERNANCE_LOCK})
    if (
        conn.scalar(
            sa.select(projects.c.id)
            .where(projects.c.id == project, projects.c.status.in_(("active", "archived")))
            .with_for_update()
        )
        is None
    ):
        raise ValueError("Project unavailable")


def protected_versions(conn: Connection, project: UUID) -> set[UUID]:
    protected = {
        identity
        for identity in conn.scalars(
            sa.select(heads.c.version_id).where(heads.c.project_id == project)
        )
    }
    for table in (turns, tasks, evidence):
        protected.update(
            conn.scalars(
                sa.select(table.c.knowledge_version_id)
                .where(table.c.project_id == project)
                .distinct()
            )
        )
    for base in conn.scalars(
        sa.select(runs.c.payload["input_snapshot"]["base_knowledge_version_id"].astext).where(
            runs.c.project_id == project, runs.c.status.in_(("queued", "running", "waiting_user"))
        )
    ):
        if base:
            protected.add(UUID(base))
    return protected


def observe_superseded(conn: Connection, project: UUID, version: UUID | None, at: datetime) -> None:
    """Called while publication owns the Project row, after the head pointer moves."""
    if version is not None and version not in protected_versions(conn, project):
        conn.execute(
            insert(retention)
            .values(
                project_id=project,
                version_id=version,
                unprotected_since=at,
            )
            .on_conflict_do_nothing()
        )


def reclaim_view_members(conn: Connection, project: UUID, version: UUID) -> None:
    event = (
        conn.execute(
            sa.select(publication_events).where(
                publication_events.c.project_id == project,
                publication_events.c.version_id == version,
            )
        )
        .mappings()
        .one()
    )
    vector = event["vector_view_id"]
    graph = event["graph_view_id"]
    live = ~is_retired(publication_events.c.project_id, publication_events.c.version_id)
    affected_chunks: set[UUID] = set()
    affected_embeddings: set[UUID] = set()
    if not conn.scalar(
        sa.select(
            sa.exists().where(
                publication_events.c.project_id == project,
                publication_events.c.vector_view_id == vector,
                live,
            )
        )
    ):
        member = sa.and_(vector_members.c.project_id == project, vector_members.c.view_id == vector)
        for chunk, embedding in conn.execute(
            sa.select(embeddings.c.chunk_id, vector_members.c.embedding_id)
            .join_from(
                vector_members,
                embeddings,
                sa.and_(
                    embeddings.c.project_id == vector_members.c.project_id,
                    embeddings.c.id == vector_members.c.embedding_id,
                ),
            )
            .where(member)
        ):
            affected_chunks.add(chunk)
            affected_embeddings.add(embedding)
        conn.execute(vector_members.delete().where(member))
    if not conn.scalar(
        sa.select(
            sa.exists().where(
                publication_events.c.project_id == project,
                publication_events.c.graph_view_id == graph,
                live,
            )
        )
    ):
        for table in (graph_extractions, graph_supports):
            affected_chunks.update(
                conn.scalars(
                    sa.select(table.c.chunk_id).where(
                        table.c.project_id == project,
                        table.c.view_id == graph,
                        table.c.chunk_id.is_not(None),
                    )
                )
            )
        for table in (graph_supports, graph_edges, graph_labels, graph_nodes, graph_extractions):
            conn.execute(
                table.delete().where(table.c.project_id == project, table.c.view_id == graph)
            )
    conn.execute(
        embeddings.delete().where(
            embeddings.c.project_id == project,
            embeddings.c.id.in_(affected_embeddings),
            ~sa.exists().where(
                vector_members.c.project_id == project,
                vector_members.c.embedding_id == embeddings.c.id,
            ),
        )
    )
    conn.execute(
        chunks.delete().where(
            chunks.c.project_id == project,
            chunks.c.id.in_(affected_chunks),
            ~sa.exists().where(
                embeddings.c.project_id == project, embeddings.c.chunk_id == chunks.c.id
            ),
            ~sa.exists().where(
                graph_extractions.c.project_id == project,
                graph_extractions.c.chunk_id == chunks.c.id,
            ),
            ~sa.exists().where(
                graph_supports.c.project_id == project, graph_supports.c.chunk_id == chunks.c.id
            ),
        )
    )


def unshared(project: UUID, identity: Any) -> Any:
    return sa.and_(
        ~sa.exists().where(
            object_build_pins.c.project_id == project, object_build_pins.c.object_id == identity
        ),
        ~sa.exists().where(
            version_object_pins.c.project_id == project,
            version_object_pins.c.object_id == identity,
            ~is_retired(version_object_pins.c.project_id, version_object_pins.c.version_id),
        ),
    )


def queue_files(conn: Connection, project: UUID) -> None:
    candidates = conn.scalars(
        sa.select(object_lifecycle.c.object_id)
        .where(
            object_lifecycle.c.project_id == project,
            object_lifecycle.c.state == "ready",
            sa.exists().where(
                version_object_pins.c.project_id == project,
                version_object_pins.c.object_id == object_lifecycle.c.object_id,
                is_retired(version_object_pins.c.project_id, version_object_pins.c.version_id),
            ),
            unshared(project, object_lifecycle.c.object_id),
            ~sa.exists().where(
                retired_files.c.project_id == project,
                retired_files.c.object_id == object_lifecycle.c.object_id,
            ),
        )
        .order_by(object_lifecycle.c.object_id)
        .with_for_update()
    ).all()
    for identity in candidates:
        still_unshared = conn.scalar(sa.select(unshared(project, identity)))
        if still_unshared:
            conn.execute(insert(retired_files).values(project_id=project, object_id=identity))
            conn.execute(
                table_manifests.delete().where(
                    table_manifests.c.project_id == project,
                    table_manifests.c.text_revision_id == identity,
                )
            )


def sweep(
    engine: Engine,
    project: UUID,
    at: datetime,
    *,
    months: int = DEFAULT_MONTHS,
    capacity: int = DEFAULT_CAPACITY,
    apply: bool = False,
) -> dict[str, Any]:
    if (
        type(months) is not int
        or not 1 <= months <= 1200
        or type(capacity) is not int
        or capacity < 1
        or at.utcoffset() is None
    ):
        raise ValueError("Invalid retention period, capacity, or timestamp")
    at = at.astimezone(UTC)
    with engine.begin() as conn:
        lock_project(conn, project)
        protected = protected_versions(conn, project)
        records = conn.execute(
            sa.select(versions.c.id, retention.c.unprotected_since)
            .outerjoin(
                retention,
                sa.and_(
                    retention.c.project_id == versions.c.project_id,
                    retention.c.version_id == versions.c.id,
                ),
            )
            .where(
                versions.c.project_id == project,
                versions.c.sealed,
                retention.c.retired_at.is_(None),
            )
            .order_by(versions.c.published_at, versions.c.id)
        ).all()
        eligible = []
        for identity, since in records:
            match = (retention.c.project_id == project, retention.c.version_id == identity)
            if identity in protected:
                if apply and since is not None:
                    conn.execute(retention.delete().where(*match))
            elif since is None:
                if apply:
                    conn.execute(
                        retention.insert().values(
                            project_id=project,
                            version_id=identity,
                            unprotected_since=at,
                        )
                    )
            elif expiration(since, months) <= at:
                eligible.append(identity)
                if apply:
                    conn.execute(retention.update().where(*match).values(retired_at=at))
                    reclaim_view_members(conn, project, identity)
        if apply:
            queue_files(conn, project)
        count = len(records) - (len(eligible) if apply else 0)
        return {
            "project_id": str(project),
            "retention_months": months,
            "capacity_versions": capacity,
            "readable_versions_before": len(records),
            "readable_versions": count,
            "capacity_warning": count > capacity,
            "eligible_versions": [str(identity) for identity in eligible],
            "retired_versions": [str(identity) for identity in eligible] if apply else [],
        }


def reclaim_files(engine: Engine, project: UUID, files: ImmutableFileStore) -> int:
    removed = 0
    while True:
        with engine.begin() as conn:
            lock_project(conn, project)
            row = conn.execute(
                sa.select(objects.c.id, objects.c.attempt_id, objects.c.sha256)
                .join(
                    retired_files,
                    sa.and_(
                        retired_files.c.project_id == objects.c.project_id,
                        retired_files.c.object_id == objects.c.id,
                    ),
                )
                .where(
                    objects.c.project_id == project,
                    retired_files.c.removed_at.is_(None),
                    unshared(project, objects.c.id),
                )
                .order_by(objects.c.id)
                .limit(1)
            ).one_or_none()
        if row is None:
            return removed
        target = files.root / str(project) / str(row.attempt_id)
        if not target.is_dir():
            raise OSError("Expected knowledge storage directory is unavailable")
        try:
            files.read(project, row.attempt_id, row.id, row.sha256)
        except FileNotFoundError:
            pass
        files.discard(project, row.attempt_id, row.id)
        # The committed marker blocks new pins. Repeated exact unlinks are harmless.
        with engine.begin() as conn:
            done = conn.execute(
                retired_files.update()
                .where(
                    retired_files.c.project_id == project,
                    retired_files.c.object_id == row.id,
                    retired_files.c.removed_at.is_(None),
                )
                .values(removed_at=datetime.now(UTC))
            )
            removed += done.rowcount


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-id", required=True, type=UUID)
    parser.add_argument("--retention-months", default=DEFAULT_MONTHS, type=int)
    parser.add_argument("--capacity-versions", default=DEFAULT_CAPACITY, type=int)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--storage-root", type=Path)
    args = parser.parse_args()
    url = os.environ.get("RPB_KNOWLEDGE_RETENTION_DATABASE_URL")
    if not url or (args.apply and not args.storage_root):
        parser.error("Set RPB_KNOWLEDGE_RETENTION_DATABASE_URL and give --storage-root for --apply")
    engine = sa.create_engine(url)
    try:
        result = sweep(
            engine,
            args.project_id,
            datetime.now(UTC),
            months=args.retention_months,
            capacity=args.capacity_versions,
            apply=args.apply,
        )
        print(json.dumps(result, ensure_ascii=False), flush=True)
        if args.apply:
            print(
                json.dumps(
                    {
                        "objects_reclaimed": reclaim_files(
                            engine, args.project_id, ImmutableFileStore(args.storage_root)
                        )
                    }
                )
            )
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
