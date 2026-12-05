"""Resolve only permitted labels and assertions against frozen source excerpts."""

from collections import defaultdict
from typing import Any
from uuid import UUID

import sqlalchemy as sa

from rpb.adapters.knowledge_build_tables import (
    graph_edges,
    graph_labels,
    graph_nodes,
    graph_supports,
)
from rpb.adapters.knowledge_paper_tables import material_revisions, paper_revisions
from rpb.adapters.knowledge_query_scope import QueryScope
from rpb.modules.knowledge.domain.graph_associations import project_edges
from rpb.modules.knowledge.domain.retrieval import RetrievalEdge, RetrievalNode


def read_graph(
    conn: Any,
    project: UUID,
    view: UUID,
    scope: QueryScope,
    chunk_rows: dict[UUID, Any],
    fragments: dict[UUID, str],
    members: set[tuple[UUID, UUID]],
) -> tuple[tuple[RetrievalNode, ...], tuple[RetrievalEdge, ...]]:

    def check_source(source: Any, label: str | None = None) -> None:
        if source["kind"] == "text":
            cid = UUID(str(source["chunk_id"]))
            chunk = chunk_rows[cid]
            start, end = source["start_offset"], source["end_offset"]
            if (
                type(start) is not int
                or type(end) is not int
                or not chunk["start_offset"] <= start < end <= chunk["end_offset"]
                or str(source["text_revision_id"]) != str(chunk["text_revision_id"])
            ):
                raise ValueError("graph support outside permitted frozen text")
            if label is not None:
                offset = chunk["start_offset"]
                if fragments[cid][start - offset : end - offset] != label:
                    raise ValueError("graph label differs from frozen text")
        elif source["kind"] == "metadata":
            member = UUID(str(source["asset_id"])), UUID(str(source["asset_revision"]))
            field = source["field"]
            if (
                member not in members
                or str(member[1]) != str(source["metadata_revision"])
                or field not in {"title", "authors"}
            ):
                raise ValueError("graph metadata outside publication")
            # Do not fetch the whole paper revision (analysis and processing may
            # carry independent private dependencies).
            value = conn.scalar(
                sa.select(paper_revisions.c.content["metadata"][field]).where(
                    paper_revisions.c.project_id == project,
                    paper_revisions.c.id == member[1],
                    paper_revisions.c.project_paper_id == member[0],
                )
            )
            if value is None and field == "title":
                value = conn.scalar(
                    sa.select(material_revisions.c.content["title"].astext).where(
                        material_revisions.c.project_id == project,
                        material_revisions.c.asset_id == member[0],
                        material_revisions.c.id == member[1],
                    )
                )
            if not value or (
                label is not None
                and (
                    (field == "title" and label != value)
                    or (field == "authors" and label not in value)
                )
            ):
                raise ValueError("graph metadata label mismatch")
        else:
            raise ValueError("unknown graph support kind")

    mention_labels = {}
    labels: dict[UUID, list[str]] = defaultdict(list)
    for row in conn.execute(
        sa.select(graph_labels).where(
            graph_labels.c.project_id == project,
            graph_labels.c.view_id == view,
            graph_labels.c.id.in_(scope.label_ids),
        )
    ).mappings():
        check_source(row["source"], row["label"])
        mention_labels[row["id"]] = row
        labels[row["node_id"]].append(row["label"])
    nodes = []
    for row in conn.execute(
        sa.select(graph_nodes).where(
            graph_nodes.c.project_id == project,
            graph_nodes.c.view_id == view,
            graph_nodes.c.id.in_(scope.node_ids),
        )
    ).mappings():
        if row["id"] not in labels:
            raise ValueError("node lost permitted label")
        asset = row["identity_key"].split(":")[0] if row["kind"] in {"paper", "material"} else None
        chunk = row["identity_key"] if row["kind"] == "chunk" else None
        if (asset is not None and asset not in {str(a) for a, _ in members}) or (
            chunk is not None and chunk not in {str(cid) for cid in chunk_rows}
        ):
            raise ValueError("node outside permitted sources")
        nodes.append(
            RetrievalNode(
                str(row["id"]), row["kind"], asset, chunk, tuple(sorted(labels[row["id"]]))
            )
        )
    supports: dict[UUID, list[Any]] = defaultdict(list)
    for row in conn.execute(
        sa.select(graph_supports).where(
            graph_supports.c.project_id == project,
            graph_supports.c.view_id == view,
            graph_supports.c.edge_id.in_(scope.edge_ids),
            graph_supports.c.id.in_(scope.support_ids),
        )
    ).mappings():
        check_source(row)
        supports[row["edge_id"]].append(row)
    edges = []
    for row in conn.execute(
        sa.select(graph_edges).where(
            graph_edges.c.project_id == project,
            graph_edges.c.view_id == view,
            graph_edges.c.id.in_(scope.edge_ids),
        )
    ).mappings():
        evidence = supports[row["id"]]
        if not evidence or row["source_id"] not in labels or row["target_id"] not in labels:
            raise ValueError("edge lost permitted support or endpoint")
        from rpb.adapters.knowledge_graph_mentions import check_endpoint_mentions

        check_endpoint_mentions(row, mention_labels, evidence)
        edges.append(retrieval_edge(row, evidence, mention_labels))
    if len(nodes) != len(scope.node_ids) or len(edges) != len(scope.edge_ids):
        raise ValueError("permitted graph membership unavailable")
    return tuple(nodes), project_edges(edges, {n.id: n.kind for n in nodes})


def retrieval_edge(row, evidence, mention_labels):
    from rpb.adapters.knowledge_graph_mentions import endpoint_evidence

    return RetrievalEdge(
        str(row["id"]),
        str(row["source_id"]),
        str(row["target_id"]),
        tuple(sorted({str(s["chunk_id"]) for s in evidence if s["kind"] == "text"})),
        all(s["kind"] == "text" for s in evidence),
        tuple(endpoint_evidence(row, mention_labels)),
        predicate=row["predicate"],
        scientific_assertion=row["scientific_assertion"],
        support_ranges=tuple(
            {
                "chunk_id": str(s["chunk_id"]),
                "text_revision_id": str(s["text_revision_id"]),
                "start_offset": s["start_offset"],
                "end_offset": s["end_offset"],
            }
            for s in sorted(evidence, key=lambda s: str(s["id"]))
            if s["kind"] == "text"
        ),
    )
