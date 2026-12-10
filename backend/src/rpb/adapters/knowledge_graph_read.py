"""Human graph navigation; called only after current Project authorization.

Unlike Agent retrieval, a legitimate human view is not narrowed by Agent policy.
All content still comes from the sealed, explicitly selected publication.
"""

from collections import defaultdict
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import sqlalchemy as sa

from rpb.adapters.knowledge_build_tables import (
    chunks,
    graph_edges,
    graph_extractions,
    graph_labels,
    graph_nodes,
    graph_supports,
    graph_views,
    publication_events,
)
from rpb.adapters.knowledge_evidence import material, material_source_pages, paper, version_record
from rpb.adapters.knowledge_graph_seal import verify_graph_view
from rpb.adapters.knowledge_paper_tables import objects
from rpb.adapters.knowledge_query_graph import read_graph
from rpb.adapters.knowledge_query_scope import QueryScope
from rpb.adapters.knowledge_table_links import graph_source_ids, source_context
from rpb.adapters.knowledge_vector_baseline import read_baseline_vectors
from rpb.adapters.material_derived_text import DERIVED_MATERIAL_LOCATIONS, PUBLISHED_PAGE_PROOFS
from rpb.adapters.runs import page
from rpb.modules.account_config.application.ports import AccountError


def verified_graph(
    conn: Any, files: Any, project: UUID, version: UUID, *, with_projection=False
) -> Any:
    record = version_record(conn, project, version)
    try:
        manifest, proof = record["manifest"], record["ready_proof"]
        baseline = read_baseline_vectors(
            conn,
            project,
            version,
            manifest["papers"],
            retained_materials=tuple(manifest.get("materials", [])),
        )
        view = UUID(manifest["graph_view_id"])
        graph = (
            conn.execute(
                sa.select(graph_views).where(
                    graph_views.c.project_id == project,
                    graph_views.c.id == view,
                    graph_views.c.sealed,
                )
            )
            .mappings()
            .one_or_none()
        )
        event = (
            conn.execute(
                sa.select(publication_events).where(
                    publication_events.c.project_id == project,
                    publication_events.c.version_id == version,
                )
            )
            .mappings()
            .one_or_none()
        )
        if (
            files is None
            or graph is None
            or event is None
            or event["graph_view_id"] != view
            or graph["run_id"] != record["source_run_id"]
            or str(view) != proof["graph_view_id"]
            or str(graph["attempt_id"]) != proof["attempt_id"]
            or str(graph["candidate_revision"]) != proof["candidate_revision"]
            or graph["dependency_digest"] != proof["dependency_set_digest"]
        ):
            raise ValueError("unavailable original graph")
        texts = {
            tid: files.read(project, attempt, tid, digest).decode("utf-8")
            for tid, (attempt, digest) in baseline.texts.items()
        }
        logical_ids = graph_source_ids(conn, project, set(baseline.members))
        rows = {
            r["id"]: r
            for r in conn.execute(
                sa.select(chunks).where(
                    chunks.c.project_id == project, chunks.c.id.in_(logical_ids)
                )
            ).mappings()
        }
        for row in rows.values():
            source_context(
                conn,
                project,
                row,
                texts[row["text_revision_id"]],
                baseline.profile.get("table_verifier_revision", ""),
            )
        fragments = {
            cid: texts[r["text_revision_id"]][r["start_offset"] : r["end_offset"]]
            for cid, r in rows.items()
        }
        if (
            verify_graph_view(
                conn,
                project,
                view,
                logical_ids,
                fragments,
                expected_counts=proof["counts"],
                build_profile=baseline.profile,
            )
            != manifest["graph_digest"]
        ):
            raise ValueError("original graph digest differs")
        tables = (graph_labels, graph_nodes, graph_edges, graph_supports)
        values = [
            list(
                conn.execute(
                    sa.select(t)
                    .where(t.c.project_id == project, t.c.view_id == view)
                    .order_by(t.c.id)
                ).mappings()
            )
            for t in tables
        ]
        labels, nodes, edges, supports = values
        scope = QueryScope(
            frozenset(rows),
            *(frozenset(r["id"] for r in group) for group in values),
            "human-authorized",
            False,
        )
        _, projected = read_graph(
            conn,
            project,
            view,
            scope,
            rows,
            fragments,
            {
                (UUID(m["project_paper_id"]), UUID(m["paper_revision_id"]))
                for m in manifest["papers"]
            }
            | {
                (UUID(m["asset_id"]), UUID(m["asset_revision"]))
                for m in manifest.get("materials", [])
            },
        )
        raw = record, nodes, labels, edges, supports, rows, texts
        return (*raw, projected) if with_projection else raw
    except OSError, ValueError, KeyError, TypeError:
        raise AccountError("STORAGE_FILE_UNAVAILABLE", 410) from None


def graph_page(
    conn: Any, files: Any, project: UUID, version: UUID, actor: UUID, secret: str, data: Any
) -> Any:
    record, nodes, labels, _, supports, _, _, edges = verified_graph(
        conn, files, project, version, with_projection=True
    )
    focus = data.get("focus_node_id")
    if focus is not None and focus not in {r["id"] for r in nodes}:
        raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
    edge_supports = defaultdict(list)
    for r in supports:
        edge_supports[str(r["edge_id"])].append(str(r["id"]))
    items = []
    member_nodes = {}
    for edge in edges:
        members = edge.members or (edge,)
        endpoints = {n for m in members for n in (m.source, m.target)}
        if focus is not None and str(focus) not in endpoints:
            continue
        shown = (
            next((m for m in members if str(focus) in (m.source, m.target)), edge)
            if focus is not None
            else edge
        )
        member_nodes[edge.id] = endpoints
        items.append(
            {
                "id": edge.id,
                "source": shown.source,
                "target": shown.target,
                "label": edge.predicate,
                "direction": "undirected" if edge.undirected else "directed",
                "sealed_edge_ids": [m.id for m in members],
                "evidence_ids": sorted(sid for m in members for sid in edge_supports[m.id]),
                **(
                    {"scientific_assertion": edge.scientific_assertion}
                    if edge.scientific_assertion
                    else {}
                ),
                **(
                    {"endpoint_mentions": list(shown.endpoint_mentions)}
                    if edge.endpoint_mentions
                    else {}
                ),
            }
        )
    batch = page(
        items, data, secret, [str(actor), str(project), str(version), str(focus), "human-graph"]
    )
    included = {UUID(e[k]) for e in batch["items"] for k in ("source", "target")}
    if focus is not None:
        included.add(focus)
    names = defaultdict(list)
    for label in labels:
        names[label["node_id"]].append(label["label"])
    return {
        "project_id": str(project),
        "knowledge_version_id": str(version),
        "quality": graph_quality(conn, project, UUID(record["manifest"]["graph_view_id"])),
        "nodes": [
            {
                "id": str(n["id"]),
                "kind": n["kind"],
                "label": " / ".join(sorted(set(names[n["id"]]))),
                "evidence_ids": sorted(
                    {
                        eid
                        for e in batch["items"]
                        if str(n["id"]) in member_nodes[e["id"]]
                        for eid in e["evidence_ids"]
                    }
                ),
            }
            for n in nodes
            if n["id"] in included
        ],
        "edges": batch["items"],
        "next_cursor": batch["next_cursor"],
    }


def resolve_support(conn: Any, files: Any, project: UUID, version: UUID, identity: UUID) -> Any:
    record, _, labels, edges, supports, rows, texts = verified_graph(conn, files, project, version)
    support = next((r for r in supports if r["id"] == identity), None)
    if support is None:
        raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
    text = support["kind"] == "text"
    chunk = rows[support["chunk_id"]] if text else None
    asset_id = chunk["asset_id"] if text else support["asset_id"]
    is_material = any(
        m["asset_id"] == str(asset_id) for m in record["manifest"].get("materials", [])
    )
    asset = (
        material(conn, project, version, asset_id, record=record, include_page_proof=text)
        if is_material
        else paper(conn, project, version, asset_id)
    )
    reference = {
        "id": str(identity),
        "project_id": str(project),
        "knowledge_version_id": str(version),
        "asset_kind": "material" if is_material else "paper",
        "asset_id": str(asset_id),
        "asset_revision": asset["asset_revision"],
        "document_asset_id": asset["document_refs"][0] if asset["document_refs"] else None,
        "text_source_kind": asset["processing"]["text_source_kind"],
        "graph_node_ids": [],
        "origin_evidence_id": None,
        "locator": {
            "kind": "text_range",
            "start_offset": support["start_offset"],
            "end_offset": support["end_offset"],
        }
        if text
        else None,
        "target": {
            "kind": "text" if text else "asset",
            "text_revision_id": str(support["text_revision_id"]) if text else None,
            "fragment_id": str(support["chunk_id"]) if text else None,
            "graph_view_id": None,
            "graph_edge_ids": [],
        },
        "resolution": {
            "checked_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            "integrity": "verified" if text else "not_checked",
            "risk_notices": [],
        },
    }
    from rpb.adapters.knowledge_graph_mentions import endpoint_evidence

    edge = next(e for e in edges if e["id"] == support["edge_id"])
    reference["direction"] = (
        "undirected"
        if edge["predicate"] == "related_to" and edge["scientific_assertion"] is None
        else "directed"
    )
    if text:
        text_id = support["text_revision_id"]
        original = texts[text_id]
        start, end = support["start_offset"], support["end_offset"]
        reference["excerpt"] = original[start:end]
        if is_material and asset["content_format"] in DERIVED_MATERIAL_LOCATIONS:
            from rpb.adapters.knowledge_files import read_file

            document = reference["document_asset_id"]
            if document is None:
                raise AccountError("STORAGE_FILE_UNAVAILABLE", 410)
            read_file(conn, files, project, version, UUID(document), asset_id, "material")
        if is_material and asset["content_format"] in PUBLISHED_PAGE_PROOFS:
            locators = conn.scalar(
                sa.select(objects.c.locators).where(
                    objects.c.project_id == project,
                    objects.c.id == text_id,
                    objects.c.material_revision_id == UUID(asset["asset_revision"]),
                    objects.c.kind == "text",
                )
            )
            reference.update(material_source_pages(asset, locators, original, start, end))
    locations = endpoint_evidence(edge, {r["id"]: r for r in labels})
    if locations:
        reference["endpoint_mentions"] = locations
    return reference


def graph_quality(conn: Any, project: UUID, view: UUID) -> dict[str, Any]:
    """Only called after version, graph seal and current human authorization checks."""
    reports = (
        conn.execute(
            sa.select(graph_extractions.c.validation_report).where(
                graph_extractions.c.project_id == project, graph_extractions.c.view_id == view
            )
        )
        .scalars()
        .all()
    )
    result = dict(
        status="complete",
        affected_chunks=0,
        legacy_chunks=0,
        accepted_entities=0,
        accepted_claims=0,
        rejected_entities=0,
        rejected_claims=0,
    )
    if any(r is not None and "proposed_mentions" in r for r in reports):
        result.update(accepted_mentions=0, rejected_mentions=0)
    for report in reports:
        if report is None:
            result["legacy_chunks"] += 1
            continue
        result["affected_chunks"] += report["status"] == "partial"
        if "proposed_mentions" in report:
            result["accepted_mentions"] += report["accepted_mentions"]
            result["rejected_mentions"] += report["proposed_mentions"] - report["accepted_mentions"]
        for kind in ("entities", "claims"):
            result["accepted_" + kind] += report["accepted_" + kind]
            result["rejected_" + kind] += report["proposed_" + kind] - report["accepted_" + kind]
    result["status"] = (
        "partial"
        if result["affected_chunks"]
        else "legacy"
        if result["legacy_chunks"]
        else "complete"
    )
    return result
