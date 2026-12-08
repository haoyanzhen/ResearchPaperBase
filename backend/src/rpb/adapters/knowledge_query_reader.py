"""Pinned, policy-filtered query input. Call only under current Project authority.

This read transaction ends before model inference. The caller must reconstruct
and compare this scope at each later dispatch and result acceptance boundary.
"""

from collections import defaultdict
from dataclasses import dataclass
from functools import partial
from typing import Any
from uuid import UUID

import sqlalchemy as sa

from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.knowledge_build_tables import (
    chunks,
    graph_edges,
    graph_extractions,
    graph_nodes,
    graph_supports,
    graph_views,
    publication_events,
    vector_views,
)
from rpb.adapters.knowledge_chunk_integrity import verify_chunk_closure
from rpb.adapters.knowledge_paper_tables import (
    object_lifecycle,
    objects,
    paper_revisions,
    version_object_pins,
)
from rpb.adapters.knowledge_query_graph import read_graph
from rpb.adapters.knowledge_query_scope import QueryScope, read_scope
from rpb.adapters.knowledge_table_links import source_context
from rpb.adapters.knowledge_tables import versions
from rpb.adapters.knowledge_vector_baseline import read_baseline_vectors
from rpb.adapters.local_embeddings import valid_profile
from rpb.adapters.research_citation_sources import CitationDocument
from rpb.modules.account_config.application.ports import AccountError
from rpb.modules.knowledge.domain.retrieval import RetrievalChunk, RetrievalEdge, RetrievalNode


@dataclass(frozen=True)
class PublishedQueryInput:
    version: UUID
    manifest_digest: str
    vector_view: UUID
    graph_view: UUID
    embedding_profile: dict[str, Any]
    scope: QueryScope
    chunks: tuple[RetrievalChunk, ...]
    chunk_rows: dict[UUID, Any]
    nodes: tuple[RetrievalNode, ...]
    edges: tuple[RetrievalEdge, ...]
    citation_documents: dict[str, CitationDocument]


def read_published_query(
    conn: Any,
    files: ImmutableFileStore,
    project: Any,
    actor: UUID,
    state: Any,
    version: UUID,
) -> PublishedQueryInput:
    try:
        return _read(conn, files, project, actor, state, version)
    except OSError, ValueError, KeyError, TypeError:
        raise AccountError("STORAGE_FILE_UNAVAILABLE", 410) from None


def _read(
    conn: Any, files: ImmutableFileStore, project: Any, actor: UUID, state: Any, version: UUID
) -> PublishedQueryInput:
    pid = project["id"]
    published = (
        conn.execute(
            sa.select(versions).where(
                versions.c.project_id == pid,
                versions.c.id == version,
                versions.c.sealed,
            )
        )
        .mappings()
        .one_or_none()
    )
    if published is None:
        raise ValueError("version unavailable")
    manifest, proof = published["manifest"], published["ready_proof"]
    baseline = read_baseline_vectors(
        conn,
        pid,
        version,
        manifest["papers"],
        retained_materials=tuple(manifest.get("materials", [])),
    )
    profile = baseline.profile["embedding"]
    if not valid_profile(profile):
        raise ValueError("embedding profile unavailable")
    vector = (
        conn.execute(
            sa.select(vector_views).where(
                vector_views.c.project_id == pid,
                vector_views.c.id == baseline.view_id,
                vector_views.c.sealed,
            )
        )
        .mappings()
        .one_or_none()
    )
    graph = (
        conn.execute(
            sa.select(graph_views)
            .select_from(
                graph_views.join(
                    publication_events,
                    sa.and_(
                        publication_events.c.project_id == graph_views.c.project_id,
                        publication_events.c.graph_view_id == graph_views.c.id,
                    ),
                )
            )
            .where(
                publication_events.c.project_id == pid,
                publication_events.c.version_id == version,
                graph_views.c.sealed,
            )
        )
        .mappings()
        .one_or_none()
    )
    if (
        vector is None
        or graph is None
        or vector["digest"] != manifest["vector_digest"]
        or graph["digest"] != manifest["graph_digest"]
        or str(graph["id"]) != manifest["graph_view_id"]
        or str(graph["id"]) != proof["graph_view_id"]
        or graph["run_id"] != published["source_run_id"]
        or str(graph["attempt_id"]) != proof["attempt_id"]
        or str(graph["candidate_revision"]) != proof["candidate_revision"]
        or graph["build_profile_id"] != vector["build_profile_id"]
        or graph["dependency_digest"] != proof["dependency_set_digest"]
    ):
        raise ValueError("sealed query view mismatch")
    # Sealed rows and publication pins are immutable. Inspect membership/counts
    # without fetching disallowed labels or metadata to recompute a global hash.
    membership = (
        ("nodes", graph_nodes),
        ("assertions", graph_edges),
        ("supports", graph_supports),
        ("extractions", graph_extractions),
    )
    counts = [
        sa.select(sa.func.count())
        .select_from(table)
        .where(table.c.project_id == pid, table.c.view_id == graph["id"])
        .scalar_subquery()
        for _, table in membership
    ]
    if tuple(conn.execute(sa.select(*counts)).one()) != tuple(
        proof["counts"][name] for name, _ in membership
    ):
        raise ValueError("sealed graph membership unavailable")
    scope = read_scope(conn, project, actor, state, baseline.view_id, graph["id"])
    rows = {
        row["id"]: dict(row)
        for row in conn.execute(
            sa.select(chunks).where(
                chunks.c.project_id == pid,
                chunks.c.id.in_(scope.chunk_ids),
            )
        ).mappings()
    }
    if set(rows) != scope.chunk_ids:
        raise ValueError("permitted chunk unavailable")
    grouped: dict[UUID, list[Any]] = defaultdict(list)
    for row in rows.values():
        grouped[row["text_revision_id"]].append(row)
    fragments = {}
    citation_documents = {}
    source_rows = (
        sa.select(
            objects,
            object_lifecycle.c.state.label("lifecycle"),
            paper_revisions.c.content["processing"]["text_source_kind"].astext.label("source_kind"),
        )
        .select_from(objects)
        .join(
            object_lifecycle,
            sa.and_(
                objects.c.project_id == object_lifecycle.c.project_id,
                objects.c.id == object_lifecycle.c.object_id,
            ),
        )
        .outerjoin(
            paper_revisions,
            sa.and_(
                objects.c.project_id == paper_revisions.c.project_id,
                objects.c.paper_revision_id == paper_revisions.c.id,
            ),
        )
        .where(objects.c.project_id == pid, objects.c.id.in_(grouped))
    )
    source_objects = {r["id"]: r for r in conn.execute(source_rows).mappings()} if grouped else {}
    # Carry only verified, permitted file identities across the transaction.
    # Raw PDF bytes are opened lazily if an actual quote needs layout confirmation.
    pdf_targets = {
        UUID(p["objects"]["file"]): p
        for p in manifest["papers"]
        if p["objects"].get("file") and UUID(p["objects"]["text"]) in grouped
    }
    pdf_readers = {}
    if pdf_targets:
        file_rows = conn.execute(
            sa.select(objects)
            .join(version_object_pins, version_object_pins.c.object_id == objects.c.id)
            .join(object_lifecycle, object_lifecycle.c.object_id == objects.c.id)
            .where(
                objects.c.project_id == pid,
                objects.c.id.in_(pdf_targets),
                objects.c.kind == "file",
                version_object_pins.c.project_id == pid,
                version_object_pins.c.version_id == version,
                object_lifecycle.c.project_id == pid,
                object_lifecycle.c.state == "ready",
            )
        ).mappings()
        for obj in file_rows:
            member = pdf_targets[obj["id"]]
            if (
                str(obj["paper_revision_id"]) == member["paper_revision_id"]
                and proof["object_digests"].get(str(obj["id"])) == obj["sha256"]
                and obj["dependencies"]
                == source_objects[UUID(member["objects"]["text"])]["dependencies"]
            ):
                pdf_readers[member["objects"]["text"]] = partial(
                    files.read, pid, obj["attempt_id"], obj["id"], obj["sha256"]
                )
    material_documents = {}
    for member in manifest.get("materials", []):
        tid = UUID(member["objects"]["text"])
        if tid not in grouped:
            continue
        from rpb.adapters.knowledge_files import read_file

        read_file(
            conn,
            files,
            pid,
            version,
            UUID(member["objects"]["file"]),
            UUID(member["asset_id"]),
            "material",
        )
        material_documents[tid] = member["objects"]["file"]
    for tid, group in grouped.items():
        obj = source_objects.get(tid)
        if obj is None or obj["lifecycle"] != "ready":
            raise ValueError("pinned object unavailable")
        attempt, digest = baseline.texts[tid]
        text = files.read(pid, attempt, tid, digest).decode("utf-8")
        manifests = set()
        structure_cache = {}
        for part in group:
            table_manifest, _ = source_context(
                conn,
                pid,
                part,
                text,
                baseline.profile.get("table_verifier_revision", ""),
                cache=structure_cache,
            )
            if table_manifest is not None:
                manifests.add(part["table_structure"]["manifest_digest"])
                binding = part["table_structure"]
                if binding["role"] == "graph_source":
                    table = next(t for t in table_manifest.tables if t.id == binding["table_id"])
                    if binding["structure_id"] == table.id:
                        part["citation_scopes"] = [
                            (r.start, r.end)
                            for r in table.regions
                            if r.kind in {"cell", "title", "caption", "note"}
                        ]
                    else:
                        # source_context has verified this separate note against its manifest.
                        part["citation_scopes"] = [(part["start_offset"], part["end_offset"])]
        vector_group = [part for part in group if part["id"] in baseline.members]
        verify_chunk_closure(
            text,
            obj,
            "material_text" if tid in material_documents else obj["source_kind"],
            vector_group,
            table_manifest_digests=manifests or None,
        )
        if (obj["source_kind"] == "full_text" or tid in material_documents) and all(
            loc["page"] is not None for loc in obj["locators"]
        ):
            citation_documents[str(tid)] = CitationDocument.from_locators(
                text, obj["locators"], pdf_readers.get(str(tid))
            )
        for row in group:
            if tid in material_documents:
                row["document_asset_id"] = material_documents[tid]
            fragments[row["id"]] = text[row["start_offset"] : row["end_offset"]]
    nodes, edges = read_graph(
        conn,
        pid,
        graph["id"],
        scope,
        rows,
        fragments,
        {(UUID(p["project_paper_id"]), UUID(p["paper_revision_id"])) for p in manifest["papers"]}
        | {(UUID(m["asset_id"]), UUID(m["asset_revision"])) for m in manifest.get("materials", [])},
    )
    return PublishedQueryInput(
        version,
        published["manifest_digest"],
        baseline.view_id,
        graph["id"],
        profile,
        scope,
        tuple(
            RetrievalChunk(str(cid), str(row["asset_id"]), fragments[cid])
            for cid, row in sorted(rows.items())
            if not row["table_structure"] or row["table_structure"]["role"] != "vector_child"
        ),
        rows,
        nodes,
        edges,
        citation_documents,
    )
