"""Read-only age and managed-byte assessment for a Project's published versions."""

import argparse
import json
import os
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.engine import Connection

from rpb.adapters.knowledge_evidence_tables import evidence
from rpb.adapters.knowledge_paper_tables import object_build_pins, objects, version_object_pins
from rpb.adapters.knowledge_retention_tables import retention, retired_files
from rpb.adapters.knowledge_tables import heads, versions
from rpb.adapters.project import projects
from rpb.adapters.research_turn_tables import turns
from rpb.adapters.review_tables import tasks
from rpb.adapters.run_tables import runs


def assess(
    conn: Connection,
    project: UUID,
    now: datetime,
    *,
    retention_days: int,
    capacity_bytes: int,
) -> dict[str, Any]:
    if (
        type(retention_days) is not int
        or not 1 <= retention_days <= 365_000
        or type(capacity_bytes) is not int
        or capacity_bytes <= 0
        or now.utcoffset() is None
    ):
        raise ValueError("Specify a positive retention period and capacity")
    # A single, explicitly read-only repeatable snapshot from the caller establishes
    # a report. Its observations cannot authorize a later deletion transaction.
    if (
        conn.scalar(
            sa.select(projects.c.id).where(
                projects.c.id == project, projects.c.status.in_(("active", "archived"))
            )
        )
        is None
    ):
        raise ValueError("Project is unavailable")
    records = (
        conn.execute(
            sa.select(
                versions.c.id,
                versions.c.base_version_id,
                versions.c.published_at,
                retention.c.retired_at,
            )
            .outerjoin(
                retention,
                sa.and_(
                    retention.c.project_id == versions.c.project_id,
                    retention.c.version_id == versions.c.id,
                ),
            )
            .where(versions.c.project_id == project, versions.c.sealed)
        )
        .mappings()
        .all()
    )
    head = conn.scalar(sa.select(heads.c.version_id).where(heads.c.project_id == project))
    protected: dict[UUID, set[str]] = {}
    if head is not None:
        protected[head] = {"default"}
    for table, reason in ((turns, "research"), (tasks, "review"), (evidence, "evidence")):
        for identity in conn.scalars(
            sa.select(table.c.knowledge_version_id).where(table.c.project_id == project).distinct()
        ):
            protected.setdefault(identity, set()).add(reason)
    for base in conn.scalars(
        sa.select(runs.c.payload["input_snapshot"]["base_knowledge_version_id"].astext).where(
            runs.c.project_id == project, runs.c.status.in_(("running", "waiting_user"))
        )
    ):
        if base:
            protected.setdefault(UUID(base), set()).add("construction")

    successor = {r["base_version_id"]: r["published_at"] for r in records}
    removal_bases = set(
        conn.scalars(
            sa.select(versions.c.base_version_id)
            .join(
                runs,
                sa.and_(
                    runs.c.project_id == versions.c.project_id,
                    runs.c.id == versions.c.source_run_id,
                ),
            )
            .where(versions.c.project_id == project, runs.c.payload.has_key("removal"))
        )
    )
    cutoff = now - timedelta(days=retention_days)
    history = {}
    for record in records:
        identity = record["id"]
        superseded = successor.get(identity)
        reasons = protected.get(identity, set())
        history[identity] = {
            "version_id": str(identity),
            "superseded_at": superseded.isoformat() if superseded else None,
            "protected_by": sorted(reasons),
            "outside_age_window": superseded is not None and superseded <= cutoff,
            "removal_history_required": identity in removal_bases,
            "retired": record["retired_at"] is not None,
        }
    object_ids: dict[UUID, tuple[int, set[UUID]]] = {}
    pins = version_object_pins
    for object_id, version_id, size in conn.execute(
        sa.select(
            pins.c.object_id,
            pins.c.version_id,
            objects.c.size_bytes,
        )
        .join_from(
            pins,
            objects,
            sa.and_(
                objects.c.project_id == pins.c.project_id,
                objects.c.id == pins.c.object_id,
            ),
        )
        .where(
            pins.c.project_id == project,
            ~sa.exists().where(
                retired_files.c.project_id == project,
                retired_files.c.object_id == pins.c.object_id,
                retired_files.c.removed_at.is_not(None),
            ),
        )
    ):
        object_ids.setdefault(object_id, (size, set()))[1].add(version_id)
    in_use = set(
        conn.scalars(
            sa.select(object_build_pins.c.object_id).where(
                object_build_pins.c.project_id == project
            )
        )
    )
    total = sum(size for size, _ in object_ids.values())
    protected_bytes = sum(
        size
        for identity, (size, members) in object_ids.items()
        if identity in in_use or any(member in protected for member in members)
    )
    retained_by_age = sum(
        size
        for identity, (size, members) in object_ids.items()
        if identity not in in_use
        and not any(member in protected for member in members)
        and any(not history[member]["outside_age_window"] for member in members)
    )
    return {
        "project_id": str(project),
        "checked_at": now.isoformat(),
        "retention_days": retention_days,
        "capacity_bytes": capacity_bytes,
        "unit": "published_file_and_text_object_bytes",
        "managed_bytes": total,
        "protected_bytes": protected_bytes,
        "retained_by_age_bytes": retained_by_age,
        "reclamation_assessed": False,
        "capacity_status": "protected_over_capacity"
        if protected_bytes > capacity_bytes
        else "over_capacity"
        if total > capacity_bytes
        else "within_capacity",
        "versions": sorted(history.values(), key=lambda record: record["version_id"]),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-id", type=UUID, required=True)
    parser.add_argument("--retention-days", type=int, required=True)
    parser.add_argument("--capacity-bytes", type=int, required=True)
    args = parser.parse_args()
    url = os.environ.get("RPB_KNOWLEDGE_REPORT_DATABASE_URL")
    if not url:
        parser.error("Specify RPB_KNOWLEDGE_REPORT_DATABASE_URL for the intended read-only target")
    engine = sa.create_engine(
        url, isolation_level="REPEATABLE READ", execution_options={"postgresql_readonly": True}
    )
    try:
        with engine.begin() as conn:
            report = assess(
                conn,
                args.project_id,
                datetime.now(UTC),
                retention_days=args.retention_days,
                capacity_bytes=args.capacity_bytes,
            )
    finally:
        engine.dispose()
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
