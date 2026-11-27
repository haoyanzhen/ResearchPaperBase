"""Bounded deterministic ranking on an already authorized, version-scoped view."""

import math
import re
import unicodedata
from collections import Counter, defaultdict, deque
from dataclasses import dataclass


@dataclass(frozen=True)
class RetrievalChunk:
    id: str
    asset_id: str
    text: str


@dataclass(frozen=True)
class RetrievalNode:
    id: str
    kind: str
    asset_id: str | None
    chunk_id: str | None
    labels: tuple[str, ...]


@dataclass(frozen=True)
class RetrievalEdge:
    id: str
    source: str
    target: str
    support_chunk_ids: tuple[str, ...]
    text_supported: bool
    endpoint_mentions: tuple[dict, ...] = ()
    predicate: str | None = None
    support_ranges: tuple[dict, ...] = ()
    scientific_assertion: dict | None = None
    members: tuple[RetrievalEdge, ...] = ()

    @property
    def undirected(self) -> bool:
        return self.predicate == "related_to" and self.scientific_assertion is None


@dataclass(frozen=True)
class RetrievalPath:
    nodes: tuple[str, ...]
    edges: tuple[str, ...]
    supports: tuple[str, ...]
    text_supported: bool
    member_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class RankedChunk:
    id: str
    score: float
    channels: tuple[str, ...]
    paths: tuple[RetrievalPath, ...]


def terms(text: str) -> list[str]:
    return _normalized_terms(unicodedata.normalize("NFKC", text).casefold())


def _normalized_terms(normalized: str) -> list[str]:
    if normalized.isascii():
        return re.findall(r"[a-z0-9]+", normalized)
    words = re.findall(r"[^\W_]+", normalized)
    for run in re.findall(r"[\u3400-\u9fff]+", normalized):
        words.extend(run)
        words.extend(run[i : i + 2] for i in range(len(run) - 1))
    return words


def lexical(query: str, chunks: tuple[RetrievalChunk, ...]) -> list[str]:
    return _lexical(set(terms(query)), chunks)


def _lexical(query_terms: set[str], chunks: tuple[RetrievalChunk, ...]) -> list[str]:
    if not query_terms:
        return []
    matches = {}
    for chunk in chunks:
        normalized = unicodedata.normalize("NFKC", chunk.text).casefold()
        # Every lexical token is a substring after normalization. Bound the
        # prefilter so a long query cannot trigger unbounded rescans per chunk.
        if len(query_terms) <= 64 and not any(t in normalized for t in query_terms):
            matches[chunk.id] = {}
            continue
        count = Counter(_normalized_terms(normalized))
        matches[chunk.id] = {t: count[t] for t in query_terms & count.keys()}
    frequency = Counter(t for match in matches.values() for t in match)
    scores = {
        identity: sum(value * math.log1p(len(chunks) / frequency[t]) for t, value in match.items())
        for identity, match in matches.items()
        if match
    }
    return sorted(
        scores,
        key=lambda identity: (-scores[identity], identity),
    )[:40]


def rrf(channels: dict[str, list[str]]) -> list[tuple[str, float, tuple[str, ...]]]:
    scores: dict[str, float] = defaultdict(float)
    sources: dict[str, list[str]] = defaultdict(list)
    for channel, identities in channels.items():
        for rank, identity in enumerate(dict.fromkeys(identities), 1):
            scores[identity] += 1 / (60 + rank)
            sources[identity].append(channel)
    return [
        (identity, scores[identity], tuple(sources[identity]))
        for identity in sorted(scores, key=lambda item: (-scores[item], item))
    ]


def retrieve_graph(
    query: str,
    chunks: tuple[RetrievalChunk, ...],
    vector: list[str],
    nodes: tuple[RetrievalNode, ...],
    edges: tuple[RetrievalEdge, ...],
) -> tuple[list[RankedChunk], dict[str, int]]:
    """Graph failure must be raised by the reader, never supplied as an empty graph.

    All inputs must already pass version and recursive source authorization. This
    function does not grant access or admit missing endpoint nodes implicitly.
    Vector ranking comes from exact SQL cosine sorting of the allowed set.
    """
    by_chunk = {chunk.id: chunk for chunk in chunks}
    by_node = {node.id: node for node in nodes}
    if len(by_chunk) != len(chunks) or len(by_node) != len(nodes):
        raise ValueError("Duplicate retrieval identity")
    if any(identity not in by_chunk for identity in vector):
        raise ValueError("Vector result outside allowed view")
    for edge in (member for group in edges for member in group.members or (group,)):
        if (
            edge.source not in by_node
            or edge.target not in by_node
            or any(identity not in by_chunk for identity in edge.support_chunk_ids)
        ):
            raise ValueError("Graph dependency outside allowed view")
    vector = list(dict.fromkeys(vector))[:40]
    exact = set(terms(query))
    lexical_ids = _lexical(exact, chunks)
    merged = rrf({"vector": vector, "lexical": lexical_ids})
    chunk_rank = {identity: rank for rank, (identity, _, _) in enumerate(merged[:20])}
    seeds: dict[str, int] = {}
    for node in nodes:
        if node.chunk_id in chunk_rank:
            seeds[node.id] = chunk_rank[node.chunk_id]
        elif any(unicodedata.normalize("NFKC", label).casefold() in exact for label in node.labels):
            seeds[node.id] = 20
    # Asset nodes and entities attached to a seed chunk are legitimate origins.
    for edge in edges:
        ranks = [chunk_rank[c] for c in edge.support_chunk_ids if c in chunk_rank]
        if ranks:
            for member in edge.members or (edge,):
                for identity in (member.source, member.target):
                    seeds[identity] = min(seeds.get(identity, 20), min(ranks))
    seed_ids = sorted(seeds, key=lambda identity: (seeds[identity], identity))[:20]
    adjacent: dict[str, list[tuple[RetrievalEdge, RetrievalEdge]]] = defaultdict(list)
    for edge in sorted(edges, key=lambda item: item.id):
        for member in edge.members or (edge,):
            adjacent[member.source].append((edge, member))
            if member.target != member.source:
                adjacent[member.target].append((edge, member))
    asset_chunks: dict[str, list[str]] = defaultdict(list)
    for chunk in chunks:
        asset_chunks[chunk.asset_id].append(chunk.id)
    candidates: dict[str, tuple[int, int, str]] = {}
    paths: dict[str, list[RetrievalPath]] = defaultdict(list)
    queue = deque(
        (identity, seeds[identity], RetrievalPath((identity,), (), (), True))
        for identity in seed_ids
    )
    visited: set[tuple[str, tuple[str, ...]]] = set()
    neutral_paths = set()
    expanded = 0
    while queue and expanded < 200:
        identity, rank, path = queue.popleft()
        if len(path.edges) >= 2:
            continue
        for edge, member in adjacent[identity][:20]:
            if expanded >= 200:
                break
            target = member.target if member.source == identity else member.source
            if target in path.nodes:
                continue
            signature = (target, (*path.edges, edge.id))
            if signature in visited:
                continue
            visited.add(signature)
            logical_path = (*path.edges, edge.id)
            if edge.undirected:
                if logical_path not in neutral_paths:
                    expanded += 1
                    neutral_paths.add(logical_path)
            else:
                expanded += 1
            trail = RetrievalPath(
                (*path.nodes, target),
                (*path.edges, edge.id),
                tuple(dict.fromkeys((*path.supports, *edge.support_chunk_ids))),
                path.text_supported and edge.text_supported,
                (*path.member_ids, member.id),
            )
            node = by_node[target]
            hits = set(trail.supports)
            if node.chunk_id in by_chunk:
                hits.add(node.chunk_id)
            if node.asset_id:
                hits.update(asset_chunks[node.asset_id])
            for chunk_id in sorted(hits):
                priority = (len(trail.edges), rank, chunk_id)
                candidates[chunk_id] = min(candidates.get(chunk_id, priority), priority)
                if edge.undirected and any(p.edges == trail.edges for p in paths[chunk_id]):
                    continue
                if trail not in paths[chunk_id]:
                    paths[chunk_id].append(trail)
            queue.append((target, rank, trail))
    graph_ids = sorted(candidates, key=lambda identity: candidates[identity])
    ranking = rrf({"vector": vector, "lexical": lexical_ids, "graph": graph_ids})
    result = [
        RankedChunk(identity, score, channels, tuple(paths[identity]))
        for identity, score, channels in ranking
    ]
    return result, {
        "vector_count": len(vector),
        "lexical_count": len(lexical_ids),
        "graph_seed_count": len(seed_ids),
        "graph_edge_count": expanded,
        "graph_chunk_count": len(graph_ids),
    }
