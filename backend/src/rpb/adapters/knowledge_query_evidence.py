"""Prepare deterministic evidence candidates; persistence belongs to the caller."""

import hashlib
from dataclasses import replace
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from rpb.adapters.knowledge_query_reader import PublishedQueryInput
from rpb.modules.knowledge.domain.evidence_budget import (
    EvidenceCandidate,
    GenerationCapacity,
    PackedEvidence,
    pack_evidence,
)
from rpb.modules.knowledge.domain.retrieval import RankedChunk


def pack_ranked_evidence(
    project: UUID,
    data: PublishedQueryInput,
    ranking: list[RankedChunk],
    capacity: GenerationCapacity,
    explicit_budget: int,
) -> PackedEvidence:
    """Keep complete high-ranked source chunks when their overlap chain cannot fit."""
    base, budget = capacity.remaining(explicit_budget)
    limited = False
    hits = {hit.id: hit for hit in ranking}
    measured: dict[tuple[str, ...], int] = {}

    def fits(candidate: EvidenceCandidate, members: list[str]) -> bool:
        key = tuple(members)
        if key not in measured:
            total = capacity.count_request([candidate.item])
            if type(total) is not int or total < 0:
                raise ValueError("invalid target tokenizer count")
            measured[key] = total - base
        return measured[key] <= budget

    while True:
        groups: dict[str, list[str]] = {}
        candidates = evidence_candidates(project, data, ranking, groups=groups)
        discard: set[str] = set()
        for candidate in candidates:
            members = groups.get(candidate.id)
            if not members or fits(candidate, members):
                continue
            # A broad wrapper can fail even when a narrower original excerpt fits.
            # Before preferring a ranked subset, check that its first chunk alone is usable.
            first = members[0]
            (single,) = evidence_candidates(project, data, [replace(hits[first], paths=())])
            if fits(single, [first]):
                discard.update(members[(len(members) + 1) // 2 :])
            else:
                discard.add(first)
        if not discard:
            packed = pack_evidence(candidates, capacity, explicit_budget)
            return replace(packed, budget_limited=True) if limited else packed
        limited = True
        ranking = [
            replace(hit, paths=tuple(p for p in hit.paths if discard.isdisjoint(p.supports)))
            for hit in ranking
            if hit.id not in discard
        ]


def evidence_candidates(
    project: UUID,
    data: PublishedQueryInput,
    ranking: list[RankedChunk],
    *,
    groups: dict[str, list[str]] | None = None,
) -> tuple[EvidenceCandidate, ...]:
    fragments = {chunk.id: chunk.text for chunk in data.chunks}
    ranking = list(ranking)
    included = {hit.id for hit in ranking}
    for hit in list(ranking):
        binding = data.chunk_rows[UUID(hit.id)].get("table_structure")
        if binding and binding["role"] == "graph_source":
            for identity in binding["graph_source_ids"]:
                if identity not in fragments or UUID(identity) not in data.scope.chunk_ids:
                    raise ValueError("logical table evidence context is unavailable")
                if identity not in included:
                    ranking.append(RankedChunk(identity, hit.score, ("table_context",), ()))
                    included.add(identity)
    rank = {hit.id: index for index, hit in enumerate(ranking)}
    if len(rank) != len(ranking):
        raise ValueError("duplicate ranked evidence")
    grouped: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
    for hit in ranking:
        row = data.chunk_rows[UUID(hit.id)]
        key = row["asset_id"], row["asset_revision"], row["text_revision_id"], row["source_kind"]
        grouped.setdefault(key, []).append({"row": row, "hit": hit, "text": fragments[hit.id]})
    merged = []
    for key, parts in grouped.items():
        parts.sort(key=lambda part: (part["row"]["start_offset"], part["row"]["end_offset"]))
        current = None
        for part in parts:
            row = part["row"]
            start, end = row["start_offset"], row["end_offset"]
            if len(part["text"]) != end - start:
                raise ValueError("excerpt length differs from frozen locator")
            if current is None or start >= current["end"]:
                current = {
                    "key": key,
                    "start": start,
                    "end": end,
                    "text": part["text"],
                    "parts": [part],
                }
                merged.append(current)
            else:
                overlap = min(current["end"], end) - start
                relative = start - current["start"]
                if current["text"][relative : relative + overlap] != part["text"][:overlap]:
                    raise ValueError("overlapping source excerpts disagree")
                if end > current["end"]:
                    current["text"] += part["text"][overlap:]
                    current["end"] = end
                current["parts"].append(part)
    merged.sort(key=lambda group: min(rank[part["hit"].id] for part in group["parts"]))
    mapping = {}
    for group in merged:
        asset, revision, text_revision, source = group["key"]
        identity = str(
            uuid5(
                NAMESPACE_URL,
                ":".join(
                    map(
                        str,
                        (
                            "rpb-evidence-v1",
                            project,
                            data.version,
                            asset,
                            revision,
                            text_revision,
                            group["start"],
                            group["end"],
                        ),
                    )
                ),
            )
        )
        group["id"] = identity
        for part in group["parts"]:
            mapping[part["hit"].id] = identity
    edges_by_id = {edge.id: edge for edge in data.edges}
    result = []
    for group in merged:
        asset, revision, text_revision, source = group["key"]
        parts = group["parts"]
        document = None
        if source == "material_text":
            documents = {part["row"].get("document_asset_id") for part in parts}
            if len(documents) != 1 or None in documents:
                raise ValueError("material evidence requires one pinned original file")
            document = str(UUID(str(documents.pop())))
        reference = {
            "id": group["id"],
            "project_id": str(project),
            "knowledge_version_id": str(data.version),
            "asset_kind": "material" if source == "material_text" else "paper",
            "asset_id": str(asset),
            "asset_revision": str(revision),
            "document_asset_id": document,
            "text_source_kind": source,
            "graph_node_ids": [],
            "origin_evidence_id": None,
            "locator": {
                "kind": "text_range",
                "start_offset": group["start"],
                "end_offset": group["end"],
            },
            "target": {
                "kind": "text",
                "text_revision_id": str(text_revision),
                "fragment_id": parts[0]["hit"].id if len(parts) == 1 else None,
                "graph_view_id": None,
                "graph_edge_ids": [],
            },
        }
        paths = []
        for part in parts:
            for path in part["hit"].paths:
                if not path.text_supported:
                    continue
                if not path.supports or any(cid not in mapping for cid in path.supports):
                    raise ValueError("graph support missing from candidate excerpts")
                value = {
                    "graph_view_id": str(data.graph_view),
                    "node_ids": list(path.nodes),
                    "edge_ids": list(path.edges),
                    "support_evidence_ids": sorted({mapping[cid] for cid in path.supports}),
                }
                steps = []
                for i, edge_id in enumerate(path.edges):
                    edge = edges_by_id[edge_id]
                    member = edge
                    if edge.members:
                        nodes = {path.nodes[i], path.nodes[i + 1]}
                        traversed = [
                            m
                            for m in edge.members
                            if {m.source, m.target} == nodes
                            and (not path.member_ids or m.id == path.member_ids[i])
                        ]
                        if len(traversed) != 1:
                            raise ValueError(
                                "graph path must identify its traversed association member"
                            )
                        member = traversed[0]
                    steps.append((edge, member))
                directed_edges = [
                    {
                        "edge_id": edge.id,
                        "source": edge.source,
                        "predicate": edge.predicate,
                        "target": edge.target,
                        **(
                            {"scientific_assertion": edge.scientific_assertion}
                            if edge.scientific_assertion
                            else {}
                        ),
                        "supports": [
                            {**support, "evidence_id": mapping[support["chunk_id"]]}
                            for support in edge.support_ranges
                        ],
                    }
                    for edge, _ in steps
                    if edge.predicate is not None and not edge.undirected
                ]
                if directed_edges:
                    value["directed_edges"] = directed_edges
                associations = [
                    {
                        "edge_id": edge.id,
                        "predicate": edge.predicate,
                        "endpoints": [member.source, member.target],
                        "sealed_edge_ids": [m.id for m in edge.members or (edge,)],
                        "supports": [
                            {**support, "evidence_id": mapping[support["chunk_id"]]}
                            for support in edge.support_ranges
                        ],
                    }
                    for edge, member in steps
                    if edge.undirected
                ]
                if associations:
                    value["undirected_edges"] = associations
                endpoints = [
                    {"edge_id": edge.id, "mentions": list(member.endpoint_mentions)}
                    for edge, member in steps
                    if member.endpoint_mentions
                ]
                if endpoints:
                    value["endpoint_mentions"] = endpoints
                if value not in paths:
                    paths.append(value)
        item = {
            "evidence": reference,
            "excerpt": group["text"],
            "source_kind": source,
            "chunk_id": parts[0]["hit"].id,
            "score": max(part["hit"].score for part in parts),
            "channels": sorted({channel for part in parts for channel in part["hit"].channels}),
            "graph_paths": [],
        }
        table_parts = [
            part["row"]
            for part in parts
            if (part["row"].get("table_structure") or {}).get("role") == "graph_source"
        ]
        if table_parts:
            item["citation_structure"] = "table"
            item["citation_cell_ranges"] = [
                [left - group["start"], right - group["start"]]
                for row in table_parts
                for left, right in row.get("citation_scopes", ())
            ]
        required = set()
        for part in parts:
            binding = part["row"].get("table_structure")
            if binding and binding["role"] == "graph_source":
                required.update(mapping[identity] for identity in binding["graph_source_ids"])
        required.discard(group["id"])
        if groups is not None and len(parts) > 1 and not table_parts:
            groups[group["id"]] = sorted((part["hit"].id for part in parts), key=rank.__getitem__)
        result.append(EvidenceCandidate(group["id"], item, tuple(paths), tuple(sorted(required))))
    return tuple(result)


def excerpt_digest(item: dict[str, Any]) -> str:
    return hashlib.sha256(item["excerpt"].encode()).hexdigest()
