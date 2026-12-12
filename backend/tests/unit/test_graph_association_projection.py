from dataclasses import replace

import pytest

from rpb.modules.knowledge.domain.graph_associations import project_edges
from rpb.modules.knowledge.domain.retrieval import (
    RetrievalChunk,
    RetrievalEdge,
    RetrievalNode,
    retrieve_graph,
)


def association(edge, chunk, reverse=False, revision="r", shift=0, end=100):
    left, right = ("A", 12 + shift, 13 + shift), ("B", 32, 33)
    endpoints = (right, left) if reverse else (left, right)
    mentions = tuple(
        dict(
            endpoint=side,
            entity_id=chunk + label,
            chunk_id=chunk,
            text_revision_id=revision,
            start_offset=start,
            end_offset=stop,
            quote=label,
            mention_id=edge + side,
        )
        for side, (label, start, stop) in zip(("source", "target"), endpoints, strict=True)
    )
    return RetrievalEdge(
        edge,
        mentions[0]["entity_id"],
        mentions[1]["entity_id"],
        (chunk,),
        True,
        mentions,
        "related_to",
        (dict(chunk_id=chunk, text_revision_id=revision, start_offset=0, end_offset=end),),
    )


def kinds(edges):
    return {n: "concept" for e in edges for n in (e.source, e.target)}


@pytest.mark.parametrize("reverse", [True, False])
def test_distinct_fragments_same_asserted_occurrences_form_one_neutral_observation(reverse):
    first, second = association("a", "c1"), association("b", "c2", reverse)
    edges = project_edges([second, first], kinds([second, first]))
    assert len(edges) == 1 and edges[0].id == "a" and edges[0].undirected
    assert edges[0].members == (first, second)
    assert {r["chunk_id"] for r in edges[0].support_ranges} == {"c1", "c2"}
    # Filtering an inadmissible member before projection cannot restore it.
    assert project_edges([second], kinds([second])) == (second,)
    nodes = tuple(
        RetrievalNode(i, "concept", None, None, ("seed",)) for i in kinds([first, second])
    )
    chunks = tuple(RetrievalChunk(c, "paper", "text") for c in ("c1", "c2"))
    hits, stats = retrieve_graph("seed", chunks, ["c1", "c2"], nodes, edges)
    assert stats["graph_edge_count"] == 1
    assert len(hits) == 2 and all(
        len(hit.paths) == 1 and hit.paths[0].edges == ("a",) for hit in hits
    )
    assert all(set(hit.paths[0].supports) == {"c1", "c2"} for hit in hits)


def test_same_spelling_or_support_alone_cannot_merge_edges():
    first = association("a", "c1")
    for second in (
        association("b", "c2", revision="other"),
        association("b", "c2", shift=2),
        association("b", "c2", end=99),
        association("b", "c1"),
        replace(association("b", "c2"), endpoint_mentions=()),
        replace(association("b", "c2"), scientific_assertion={"polarity": "negative"}),
        replace(association("b", "c2"), predicate="uses_method"),
    ):
        assert project_edges([first, second], kinds([first, second])) == (first, second)
    second = association("b", "c2")
    node_kinds = kinds([first, second]) | {second.source: "method"}
    assert project_edges([second, first], node_kinds) == (first, second)


def test_related_to_with_a_verified_scientific_assertion_remains_directional():
    first, second = (
        replace(association(e, c, r), scientific_assertion={"qualifier": "necessary_only"})
        for e, c, r in (("1", "a", False), ("2", "b", True))
    )
    result = project_edges([second, first], kinds([first, second]))
    assert result == (first, second) and not any(e.undirected for e in result)
