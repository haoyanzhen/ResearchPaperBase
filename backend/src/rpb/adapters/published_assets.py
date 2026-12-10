"""Read published asset pages in the authorized Project transaction."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, cast
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.engine import Connection

from rpb.adapters.knowledge_baseline_papers import baseline_papers
from rpb.adapters.knowledge_build_tables import graph_nodes
from rpb.adapters.knowledge_evidence import material, version_record
from rpb.adapters.knowledge_paper_tables import paper_revisions
from rpb.adapters.knowledge_tables import heads
from rpb.adapters.run_tables import runs
from rpb.adapters.runs import page
from rpb.adapters.search_terms import TermStore
from rpb.modules.knowledge.application.published_assets import (
    PublishedAssetKind,
    PublishedAssetRead,
)


class PublishedAssetStore:
    def __init__(self, terms: TermStore) -> None:
        self.terms = terms

    @contextmanager
    def __call__(self, token: str) -> Iterator[PublishedAssetRead]:
        with self.terms.account.authorized_connection(token, None) as (conn, actor):
            yield _PublishedAssetRead(conn, actor, self.terms)


class _PublishedAssetRead:
    def __init__(self, conn: Connection, actor_id: UUID, terms: TermStore) -> None:
        self.conn, self.actor_id, self.terms = conn, actor_id, terms

    def require_project(self, project_id: UUID) -> None:
        self.terms.project(self.conn, self.actor_id, project_id)

    def default_version(self, project_id: UUID) -> UUID | None:
        return self.conn.scalar(
            sa.select(heads.c.version_id).where(heads.c.project_id == project_id)
        )

    def list_page(
        self,
        project_id: UUID,
        version: UUID,
        asset_kind: PublishedAssetKind,
        page_size: int,
        cursor: str | None,
    ) -> tuple[list[dict[str, Any]], str | None]:
        record = version_record(self.conn, project_id, version)
        if asset_kind == "materials":
            items = [
                {"id": member["asset_id"]}
                for member in sorted(
                    record["manifest"].get("materials", []), key=lambda member: member["asset_id"]
                )
            ]
        else:
            items = paper_items(self.conn, project_id, version, record)
        source_run = cast(
            "dict[str, Any]",
            self.conn.scalar(sa.select(runs.c.payload).where(runs.c.id == record["source_run_id"])),
        )
        result = page(
            items,
            {"page_size": page_size, "cursor": cursor},
            source_run["confirmation_secret"],
            [str(self.actor_id), str(project_id), str(version), asset_kind],
        )
        if asset_kind == "materials":
            result["items"] = [
                material_item(
                    material(self.conn, project_id, version, UUID(item["id"]), record=record)
                )
                for item in result["items"]
            ]
        return result["items"], result["next_cursor"]


def material_item(item: dict[str, Any]) -> dict[str, Any]:
    return {
        key: item[key]
        for key in (
            "id",
            "project_id",
            "knowledge_version_id",
            "asset_revision",
            "title",
            "content_format",
            "analysis",
            "document_refs",
            "graph_refs",
            "unavailable_reason",
        )
    } | {
        "primary_source": item["source"],
        "processing": {
            key: item["processing"][key]
            for key in ("status", "text_source_kind", "failure_reason", "participates_in_knowledge")
        },
    }


def paper_items(
    conn: Connection, project_id: UUID, version: UUID, record: Any
) -> list[dict[str, Any]]:
    members = baseline_papers(
        conn,
        {
            "project_id": str(project_id),
            "input_snapshot": {"base_knowledge_version_id": str(version)},
        },
    )
    file_refs = {
        p["paper_revision_id"]: p.get("objects", {}).get("file")
        for p in record["manifest"]["papers"]
    }
    graph_rows = conn.execute(
        sa.select(graph_nodes.c.identity_key, graph_nodes.c.id).where(
            graph_nodes.c.project_id == project_id,
            graph_nodes.c.view_id == UUID(record["manifest"]["graph_view_id"]),
            graph_nodes.c.kind == "paper",
        )
    ).all()
    graph_refs = {identity: node_id for identity, node_id in graph_rows}
    items = []
    for member in members:
        body = cast(
            "dict[str, Any]",
            conn.scalar(
                sa.select(paper_revisions.c.content).where(
                    paper_revisions.c.project_id == project_id,
                    paper_revisions.c.id == UUID(member["paper_revision_id"]),
                )
            ),
        )
        processing = body["processing"]
        items.append(
            {
                "id": member["project_paper_id"],
                "project_id": str(project_id),
                "knowledge_version_id": str(version),
                "asset_revision": member["paper_revision_id"],
                "title": body["metadata"]["title"],
                "metadata": body["metadata"],
                "analysis": body["analysis"],
                "screening": body["screening"],
                "document_refs": [file_refs[member["paper_revision_id"]]]
                if file_refs[member["paper_revision_id"]]
                else [],
                "graph_refs": [
                    str(graph_refs[member["project_paper_id"] + ":" + member["paper_revision_id"]])
                ],
                "unavailable_reason": None,
                "processing": {
                    k: (True if k == "participates_in_knowledge" else processing.get(k))
                    for k in (
                        "status",
                        "text_source_kind",
                        "failure_reason",
                        "participates_in_knowledge",
                    )
                },
            }
        )
    return items
