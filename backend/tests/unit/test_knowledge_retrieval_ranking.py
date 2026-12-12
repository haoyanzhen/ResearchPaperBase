"""A09 query ranking: real graph semantics tested separately from storage/provider."""

import pytest

from rpb.modules.knowledge.domain.retrieval import (
    RetrievalChunk,
    RetrievalEdge,
    RetrievalNode,
    lexical,
    retrieve_graph,
    rrf,
)


def graph():
    chunks = (RetrievalChunk("ca", "a", "seed"), RetrievalChunk("cb", "b", "neighbor"))
    nodes = (
        RetrievalNode("a", "paper", "a", None, ("A",)),
        RetrievalNode("m", "method", None, None, ("shared method",)),
        RetrievalNode("b", "paper", "b", None, ("B",)),
    )
    edges = (
        RetrievalEdge("am", "a", "m", ("ca",), True),
        RetrievalEdge("bm", "b", "m", ("cb",), True),
    )
    return chunks, nodes, edges


def test_shared_method_reverse_navigation_keeps_original_edge_identity():
    chunks, nodes, edges = graph()
    actual, trace = retrieve_graph("A", chunks, ["ca", "cb"], nodes, edges)
    result = next(item for item in actual if item.id == "cb")
    assert result.channels == ("vector",)
    assert any(
        path.nodes == ("a", "m", "b") and path.edges == ("am", "bm") for path in result.paths
    )
    assert trace["graph_edge_count"] <= 200
    without, _ = retrieve_graph("A", chunks, ["ca", "cb"], nodes, ())
    assert [(h.id, h.score) for h in actual] == [(h.id, h.score) for h in without]
    assert not any(hit.paths for hit in without)
    assert edges[1].source == "b" and edges[1].target == "m"


def test_unauthorized_bridge_is_not_silently_reintroduced():
    chunks, nodes, edges = graph()
    with pytest.raises(ValueError, match="outside allowed"):
        retrieve_graph("A", chunks, ["ca"], (nodes[0], nodes[2]), edges)
    actual, _ = retrieve_graph("A", chunks, ["ca"], (nodes[0], nodes[2]), ())
    assert [item.id for item in actual] == ["ca"]


def test_rrf_counts_ranks_once_and_stable_ties():
    assert rrf({"vector": ["b", "a", "b"], "lexical": ["a", "b"]}) == [
        ("a", 1 / 61 + 1 / 62, ("vector", "lexical")),
        ("b", 1 / 61 + 1 / 62, ("vector", "lexical")),
    ]


def test_lexical_uses_unicode_and_only_supplied_allowed_corpus():
    chunks = (RetrievalChunk("a", "a", "图谱检索"), RetrievalChunk("b", "b", "无关"))
    assert lexical("图谱", chunks) == ["a"]
    assert lexical("!!!", chunks) == []


def test_graph_metadata_navigation_does_not_claim_text_support():
    chunks, nodes, _ = graph()
    actual, _ = retrieve_graph(
        "A",
        chunks,
        ["ca"],
        nodes,
        (RetrievalEdge("am", "a", "m", (), False), RetrievalEdge("bm", "b", "m", (), False)),
    )
    assert [item.id for item in actual] == ["ca"]
    assert not actual[0].paths


def test_graph_limits_cycles_degree_and_total_expansion():
    nodes = tuple(RetrievalNode(str(i), "paper", str(i), None, ("seed",)) for i in range(50))
    chunks = tuple(RetrievalChunk(str(i), str(i), "body") for i in range(50))
    edges = tuple(
        RetrievalEdge(f"{a:02d}-{b:02d}", str(a), str(b), (), False)
        for a in range(50)
        for b in range(50)
        if a != b
    )
    actual, trace = retrieve_graph("seed", chunks, ["0"], nodes, edges)
    assert trace["graph_seed_count"] == 20
    assert trace["graph_edge_count"] <= 200
    assert all(
        len(path.edges) <= 2 and len(set(path.nodes)) == len(path.nodes)
        for item in actual
        for path in item.paths
    )


@pytest.mark.parametrize("extra_query_terms", [0, 80])
def test_lexical_preserves_exact_boundaries_and_normalized_tokens(extra_query_terms):
    chunks = (
        RetrievalChunk("a", "p", "ＦＬＵＸ; ﬁeld; low-noise; x_32; 天文学"),
        RetrievalChunk("b", "p", "fluxes battlefield lowly 深海"),
        RetrievalChunk("c", "p", "low noise"),
    )
    extra = " ".join(f"unrelated{i}" for i in range(extra_query_terms))
    assert lexical("flux field x 32 天文 " + extra, chunks) == ["a"]
    assert lexical("LOW-noise", chunks) == ["a", "c"]
    # A substring alone cannot satisfy a word match.
    assert lexical("lux attle ois", chunks) == []


def test_lexical_weights_document_frequency_within_current_scope():
    chunks = (
        RetrievalChunk("a", "p1", "alpha alpha"),
        RetrievalChunk("b", "p2", "beta beta"),
        RetrievalChunk("c", "p3", "alpha"),
    )
    assert lexical("alpha beta", chunks) == ["b", "a", "c"]
    assert lexical("alpha beta", chunks[:2]) == ["a", "b"]


def test_document_membership_cannot_promote_or_admit_unrelated_paragraphs():
    chunks = (
        RetrievalChunk("answer", "short", "quantum memory bandwidth"),
        RetrievalChunk("neighbor", "long", "interferometry calibration"),
        RetrievalChunk("sibling", "long", "instrument overview"),
    )
    nodes = (
        RetrievalNode("method", "method", None, None, ("quantum",)),
        RetrievalNode("paper", "paper", "long", None, ()),
    )
    edges = (RetrievalEdge("mentions", "method", "paper", ("neighbor",), True),)
    vector = ["answer", "neighbor"]
    baseline, _ = retrieve_graph("quantum", chunks, vector, nodes, ())
    actual, trace = retrieve_graph("quantum", chunks, vector, nodes, edges)
    assert [(h.id, h.score) for h in actual] == [(h.id, h.score) for h in baseline]
    assert [h.id for h in actual] == ["answer", "neighbor"]
    assert actual[1].channels == ("vector",)
    assert actual[1].paths and trace["graph_edge_count"] > 0
    assert not actual[0].paths
    # Even a text-ranked sibling cannot inherit a passage's supporting edge.
    all_hits, _ = retrieve_graph("quantum", chunks, [*vector, "sibling"], nodes, edges)
    sibling = next(h for h in all_hits if h.id == "sibling")
    assert not sibling.paths and sibling.channels == ("vector",)
