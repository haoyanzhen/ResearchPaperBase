"""Read filtering for a pinned knowledge query, before ranking or plaintext reads.

The caller holds the Project authority lock and validates the sealed publication
binding. The returned scope is ephemeral and must be rebuilt after policy changes.
"""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

import sqlalchemy as sa

from rpb.adapters.knowledge_baseline_papers import content_digest
from rpb.adapters.knowledge_build_tables import (
    chunks,
    embeddings,
    graph_edges,
    graph_labels,
    graph_supports,
    vector_members,
)
from rpb.adapters.knowledge_table_links import graph_source_ids
from rpb.adapters.search_terms import allowed, classification, policy_view
from rpb.modules.account_config.application.ports import AccountError


@dataclass(frozen=True)
class QueryScope:
    chunk_ids: frozenset[UUID]
    label_ids: frozenset[UUID]
    node_ids: frozenset[UUID]
    edge_ids: frozenset[UUID]
    support_ids: frozenset[UUID]
    digest: str
    limited: bool


def dependency_allowed(lineage: Any, state: Any, actor: UUID, project: Any) -> bool:
    if not isinstance(lineage, dict):
        raise ValueError("missing knowledge dependencies")
    identities, revisions = lineage.get("source_ids"), lineage.get("source_revisions")
    if (
        not isinstance(identities, list)
        or not identities
        or not isinstance(revisions, dict)
        or set(identities) != set(revisions)
        or len(set(identities)) != len(identities)
    ):
        raise ValueError("incomplete knowledge dependencies")
    permitted = True
    for identity in identities:
        try:
            source = classification(state, project, identity)
        except AccountError:
            permitted = False
            continue
        if source["source"]["content_revision"] != revisions[identity]:
            raise ValueError("knowledge source revision unavailable")
        permitted = allowed(state, actor, project, identity) and permitted
    return permitted


def read_scope(
    conn: Any,
    project: Any,
    actor: UUID,
    state: Any,
    vector_view: UUID,
    graph_view: UUID,
) -> QueryScope:
    project_id = project["id"]
    limited = False
    dependencies: set[str] = set()

    def permit(row: Any) -> bool:
        nonlocal limited
        value = dependency_allowed(row["dependencies"], state, actor, project)
        dependencies.update(row["dependencies"]["source_ids"])
        limited |= not value
        return value

    # None of these projections contain source text, labels or node identities.
    chunk_ids = frozenset(
        row["id"]
        for row in conn.execute(
            sa.select(chunks.c.id, chunks.c.dependencies)
            .select_from(
                vector_members.join(
                    embeddings,
                    sa.and_(
                        vector_members.c.project_id == embeddings.c.project_id,
                        vector_members.c.embedding_id == embeddings.c.id,
                    ),
                ).join(
                    chunks,
                    sa.and_(
                        chunks.c.project_id == embeddings.c.project_id,
                        chunks.c.id == embeddings.c.chunk_id,
                    ),
                )
            )
            .where(
                vector_members.c.project_id == project_id, vector_members.c.view_id == vector_view
            )
        ).mappings()
        if permit(row)
    )
    logical_ids = graph_source_ids(conn, project_id, set(chunk_ids))
    logical = frozenset(
        row["id"]
        for row in conn.execute(
            sa.select(chunks.c.id, chunks.c.dependencies).where(
                chunks.c.project_id == project_id, chunks.c.id.in_(logical_ids)
            )
        ).mappings()
        if permit(row)
    )
    chunk_ids = chunk_ids | logical
    labels = list(
        conn.execute(
            sa.select(graph_labels.c.id, graph_labels.c.node_id, graph_labels.c.dependencies).where(
                graph_labels.c.project_id == project_id, graph_labels.c.view_id == graph_view
            )
        ).mappings()
    )
    permitted_labels = [row for row in labels if permit(row)]
    label_ids = frozenset(row["id"] for row in permitted_labels)
    node_ids = frozenset(row["node_id"] for row in permitted_labels)
    support_ids: set[UUID] = set()
    supported: set[UUID] = set()
    denied_support: set[UUID] = set()
    for row in conn.execute(
        sa.select(
            graph_supports.c.id,
            graph_supports.c.edge_id,
            graph_supports.c.chunk_id,
            graph_supports.c.dependencies,
        ).where(graph_supports.c.project_id == project_id, graph_supports.c.view_id == graph_view)
    ).mappings():
        if permit(row) and (row["chunk_id"] is None or row["chunk_id"] in chunk_ids):
            support_ids.add(row["id"])
            supported.add(row["edge_id"])
        else:
            denied_support.add(row["edge_id"])
    edge_ids = frozenset(
        row["id"]
        for row in conn.execute(
            sa.select(
                graph_edges.c.id,
                graph_edges.c.source_id,
                graph_edges.c.target_id,
                graph_edges.c.dependencies,
                graph_edges.c.endpoint_mentions,
            ).where(graph_edges.c.project_id == project_id, graph_edges.c.view_id == graph_view)
        ).mappings()
        if permit(row)
        and row["source_id"] in node_ids
        and row["target_id"] in node_ids
        and row["id"] in supported
        and row["id"] not in denied_support
        and (
            row["endpoint_mentions"] is None
            or all(
                identity is None or UUID(identity) in label_ids
                for identity in row["endpoint_mentions"].values()
            )
        )
    )
    scope = {
        "project": str(project_id),
        "vector_view": str(vector_view),
        "graph_view": str(graph_view),
        "policy": policy_view(state, actor, project),
        "chunks": sorted(map(str, chunk_ids)),
        "labels": sorted(map(str, label_ids)),
        "edges": sorted(map(str, edge_ids)),
        "supports": sorted(map(str, support_ids)),
        # Classification changes invalidate even a scope whose membership is unchanged.
        "classification_revisions": sorted(
            (identity, value["classification"]["revision"])
            for identity, value in state["sources"].items()
            if identity in dependencies
        ),
    }
    return QueryScope(
        chunk_ids,
        label_ids,
        node_ids,
        edge_ids,
        frozenset(support_ids),
        content_digest(scope),
        limited,
    )


def vector_candidates(
    conn: Any,
    project: UUID,
    vector_view: UUID,
    profile: str,
    scope: QueryScope,
    query_vector: list[float],
) -> list[str]:
    # Explicit PostgreSQL materialization prevents ranking outside the allowed
    # corpus. This intentionally uses exact cosine, without an ANN index.
    allowed_rows = (
        sa.select(embeddings.c.chunk_id, embeddings.c.embedding)
        .select_from(
            vector_members.join(
                embeddings,
                sa.and_(
                    vector_members.c.project_id == embeddings.c.project_id,
                    vector_members.c.embedding_id == embeddings.c.id,
                    vector_members.c.profile_id == embeddings.c.profile_id,
                ),
            )
        )
        .where(
            vector_members.c.project_id == project,
            vector_members.c.view_id == vector_view,
            embeddings.c.profile_id == profile,
            embeddings.c.chunk_id.in_(scope.chunk_ids),
        )
        .cte("allowed_vectors")
        .prefix_with("MATERIALIZED")
    )
    ranked = list(
        conn.scalars(
            sa.select(allowed_rows.c.chunk_id)
            .order_by(
                allowed_rows.c.embedding.cosine_distance(query_vector), allowed_rows.c.chunk_id
            )
            .limit(40)
        )
    )
    result = []
    for identity in ranked:
        for logical in sorted(graph_source_ids(conn, project, {identity})):
            if logical in scope.chunk_ids and str(logical) not in result:
                result.append(str(logical))
    return result
