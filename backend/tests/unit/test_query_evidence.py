from types import SimpleNamespace
from uuid import uuid4

import pytest

from rpb.adapters.knowledge_query_evidence import evidence_candidates
from rpb.modules.knowledge.domain.retrieval import (
    RankedChunk,
    RetrievalChunk,
    RetrievalEdge,
    RetrievalPath,
)


def fixture():
    project, asset, revision, text_revision = (uuid4() for _ in range(4))
    a, b, c = (uuid4() for _ in range(3))
    rows = {}
    fragments = []
    for cid, start, end, text in [(a, 0, 5, "abcde"), (b, 3, 8, "defgh"), (c, 10, 12, "kl")]:
        rows[cid] = {
            "asset_id": asset,
            "asset_revision": revision,
            "text_revision_id": text_revision,
            "source_kind": "full_text",
            "start_offset": start,
            "end_offset": end,
        }
        fragments.append(RetrievalChunk(str(cid), str(asset), text))
    data = SimpleNamespace(
        version=uuid4(),
        graph_view=uuid4(),
        chunks=tuple(fragments),
        chunk_rows=rows,
        edges=(
            RetrievalEdge(
                "edge",
                "n2",
                "n1",
                (str(a), str(b)),
                True,
                predicate="mentions",
                support_ranges=({"chunk_id": str(a), "start_offset": 1, "end_offset": 3},),
            ),
        ),
    )
    path = RetrievalPath(("n1", "n2"), ("edge",), (str(a), str(b)), True)
    ranking = [
        RankedChunk(str(a), 1, ("vector",), (path,)),
        RankedChunk(str(c), 0.5, ("graph",), ()),
        RankedChunk(str(b), 0.1, ("lexical",), ()),
    ]
    return project, data, ranking


def test_overlap_merge_rebuilds_locator_and_path_support_identity():
    project, data, ranking = fixture()
    items = evidence_candidates(project, data, ranking)
    assert len(items) == 2
    item = items[0].item
    assert item["excerpt"] == "abcdefgh"
    assert item["evidence"]["locator"] == {"kind": "text_range", "start_offset": 0, "end_offset": 8}
    assert item["evidence"]["target"]["fragment_id"] is None
    assert set(item["channels"]) == {"vector", "lexical"}
    assert items[0].paths[0]["support_evidence_ids"] == [items[0].id]
    assert items[0].paths[0]["directed_edges"] == [
        {
            "edge_id": "edge",
            "source": "n2",
            "predicate": "mentions",
            "target": "n1",
            "supports": [
                {
                    "chunk_id": ranking[0].id,
                    "start_offset": 1,
                    "end_offset": 3,
                    "evidence_id": items[0].id,
                }
            ],
        }
    ]
    assert items == evidence_candidates(project, data, ranking)
    old_id = items[0].id
    data.version = uuid4()
    assert evidence_candidates(project, data, ranking)[0].id != old_id


def test_disagreeing_overlap_and_missing_support_fail():
    project, data, ranking = fixture()
    data.chunks = (
        *data.chunks[:1],
        RetrievalChunk(data.chunks[1].id, data.chunks[1].asset_id, "XXXXX"),
        data.chunks[2],
    )
    with pytest.raises(ValueError, match="overlapping"):
        evidence_candidates(project, data, ranking)
    project, data, ranking = fixture()
    with pytest.raises(ValueError, match="support missing"):
        evidence_candidates(project, data, ranking[:1])


def test_logical_table_adds_separate_note_and_refuses_unavailable_companion():
    project, data, ranking = fixture()
    body, note = ranking[0].id, ranking[1].id
    data.scope = SimpleNamespace(chunk_ids=frozenset(data.chunk_rows))
    for identity in (body, note):
        from uuid import UUID

        data.chunk_rows[UUID(identity)]["table_structure"] = dict(
            role="graph_source", graph_source_ids=[body, note]
        )
    data.chunk_rows[UUID(body)]["citation_scopes"] = [(1, 3)]
    hit = RankedChunk(body, 1, ("vector",), ())
    result = evidence_candidates(project, data, [hit])
    assert [candidate.item["excerpt"] for candidate in result] == ["abcde", "kl"]
    assert [c.item["citation_structure"] for c in result] == ["table", "table"]
    assert result[0].item["citation_cell_ranges"] == [[1, 3]]
    assert result[1].item["citation_cell_ranges"] == []
    assert result[0].required_ids == (result[1].id,)
    assert result[1].required_ids == (result[0].id,)
    data.scope = SimpleNamespace(chunk_ids=frozenset({UUID(body)}))
    with pytest.raises(ValueError, match="context is unavailable"):
        evidence_candidates(project, data, [hit])


def test_metadata_navigation_never_becomes_model_visible_path():
    project, data, ranking = fixture()
    ranking = [
        RankedChunk(
            ranking[0].id,
            1,
            ("graph",),
            (RetrievalPath(("a", "b"), ("metadata-edge",), (), False),),
        )
    ]
    result = evidence_candidates(project, data, ranking)
    assert result[0].paths == () and result[0].item["graph_paths"] == []
    assert result[0].item["channels"] == ["graph"]


def test_relation_mentions_survive_evidence_pack():
    from rpb.modules.knowledge.domain.retrieval import RetrievalEdge

    project, data, ranking = fixture()
    mention = {
        "endpoint": "target",
        "entity_id": "n2",
        "mention_id": "m",
        "text_revision_id": str(next(iter(data.chunk_rows.values()))["text_revision_id"]),
        "start_offset": 3,
        "end_offset": 5,
        "quote": "de",
    }
    data.edges = (
        RetrievalEdge("edge", "n1", "n2", tuple(x.id for x in data.chunks[:2]), True, (mention,)),
    )
    items = evidence_candidates(project, data, ranking)
    assert items[0].paths[0]["endpoint_mentions"] == [{"edge_id": "edge", "mentions": [mention]}]


def test_two_edge_path_keeps_endpoint_bindings_in_path_order():
    from dataclasses import replace

    project, data, ranking = fixture()
    first = replace(data.edges[0], endpoint_mentions=({"endpoint": "target", "entity_id": "n1"},))
    second = replace(
        first,
        id="second",
        source="n1",
        target="n3",
        endpoint_mentions=({"endpoint": "target", "entity_id": "n3"},),
    )
    hit = ranking[0]
    ranking[0] = replace(
        hit, paths=(replace(hit.paths[0], nodes=("n2", "n1", "n3"), edges=("edge", "second")),)
    )
    for order in ((second, first), (first, second)):
        data.edges = order
        path = evidence_candidates(project, data, ranking)[0].paths[0]
        assert [e["edge_id"] for e in path["endpoint_mentions"]] == path["edge_ids"]
        assert [e["mentions"][0]["entity_id"] for e in path["endpoint_mentions"]] == ["n1", "n3"]


def test_neutral_association_exposes_both_sealed_origins_and_one_citation():
    from dataclasses import replace

    project, data, ranking = fixture()
    original = replace(data.edges[0], predicate="related_to")
    alias = replace(
        original,
        id="overlap",
        source="n1b",
        target="n2b",
        support_ranges=({"chunk_id": ranking[2].id, "start_offset": 3, "end_offset": 5},),
    )
    primary = replace(
        original, support_ranges=({**alias.support_ranges[0], "chunk_id": ranking[0].id},)
    )
    data.edges = (
        replace(
            primary,
            members=(primary, alias),
            support_ranges=(*primary.support_ranges, *alias.support_ranges),
        ),
    )
    candidate = evidence_candidates(project, data, ranking)[0]
    path = candidate.paths[0]
    assert "directed_edges" not in path
    (association,) = path["undirected_edges"]
    assert association["endpoints"] == ["n2", "n1"]
    assert association["sealed_edge_ids"] == ["edge", "overlap"]
    assert [s["chunk_id"] for s in association["supports"]] == [ranking[0].id, ranking[2].id]
    assert {s["evidence_id"] for s in association["supports"]} == {candidate.id}


def test_nonrepresentative_traversal_uses_its_own_occurrences_in_evidence():
    from dataclasses import replace

    from rpb.modules.knowledge.domain.retrieval import RetrievalNode, retrieve_graph

    project, data, _ = fixture()
    members = []
    for index, (chunk, left, right) in enumerate(
        [(data.chunks[0], "x", "y"), (data.chunks[1], "yb", "xb")]
    ):
        members.append(
            RetrievalEdge(
                str(index),
                left,
                right,
                (chunk.id,),
                True,
                tuple(
                    {
                        "endpoint": side,
                        "entity_id": node,
                        "mention_id": f"{node}-occurrence",
                        "chunk_id": chunk.id,
                    }
                    for side, node in [("source", left), ("target", right)]
                ),
                "related_to",
                ({"chunk_id": chunk.id, "start_offset": 3, "end_offset": 5},),
            )
        )
    data.edges = (
        replace(
            members[0],
            members=tuple(members),
            support_chunk_ids=tuple(m.support_chunk_ids[0] for m in members),
            support_ranges=tuple(m.support_ranges[0] for m in members),
        ),
    )
    nodes = tuple(
        RetrievalNode(n, "concept", None, None, ("alias",) if n == "xb" else ())
        for n in ("x", "y", "xb", "yb")
    )
    # Text retrieval includes both supporting chunks below the top-20 graph seeds.
    # Only the alias label starts the traversal, through the nonrepresentative edge.
    seed_chunks = tuple(RetrievalChunk(f"seed-{i}", "other", "other") for i in range(20))
    ranked_supports = data.chunks[:2]
    corpus = (*seed_chunks, *ranked_supports)
    ranked, _ = retrieve_graph("alias", corpus, [c.id for c in corpus], nodes, data.edges)
    hits = [hit for hit in ranked if hit.paths]
    assert {hit.id for hit in hits} == {c.id for c in ranked_supports}
    (candidate,) = evidence_candidates(project, data, hits)
    (path,) = candidate.paths
    assert path["node_ids"] == ["xb", "yb"] and path["edge_ids"] == ["0"]
    (edge,) = path["undirected_edges"]
    assert edge["endpoints"] == ["yb", "xb"] and edge["sealed_edge_ids"] == ["0", "1"]
    assert path["endpoint_mentions"] == [
        {"edge_id": "0", "mentions": list(members[1].endpoint_mentions)}
    ]
    assert {s["chunk_id"] for s in edge["supports"]} == {chunk.id for chunk in data.chunks[:2]}


def test_oversized_overlap_chain_keeps_ranked_source_instead_of_irrelevant_paper():
    from rpb.adapters.knowledge_query_evidence import pack_ranked_evidence
    from rpb.modules.knowledge.domain.evidence_budget import GenerationCapacity

    project, data, ranking = fixture()
    data.edges = ()
    high, low, unrelated = data.chunks
    data.chunk_rows[next(k for k in data.chunk_rows if str(k) == unrelated.id)]["asset_id"] = (
        uuid4()
    )
    hits = [
        RankedChunk(cid, 1 / rank, ("vector",), ())
        for rank, cid in enumerate((low.id, high.id, unrelated.id), 1)
    ]
    # Corpus-selected adjacent chunks each fit. The whole merged range does not.
    capacity = GenerationCapacity(
        "test", "v1", 100, 1, 1, lambda items: sum(len(item["excerpt"]) for item in items)
    )

    def packed(budget):
        packed = pack_ranked_evidence(project, data, hits, capacity, budget)
        assert packed.budget_limited
        return packed.items

    result = packed(7)
    assert [item["excerpt"] for item in result] == ["defgh", "kl"]
    assert result[0]["evidence"]["locator"] == dict(kind="text_range", start_offset=3, end_offset=8)
    assert result[0]["evidence"]["target"]["fragment_id"] == low.id
    assert packed(8)[0]["excerpt"] == "abcdefgh"
    assert packed(8)[0]["evidence"]["id"] != result[0]["evidence"]["id"]


def test_oversized_source_cannot_retain_path_through_discarded_support():
    from rpb.adapters.knowledge_query_evidence import pack_ranked_evidence
    from rpb.modules.knowledge.domain.evidence_budget import GenerationCapacity

    project, data, ranking = fixture()
    capacity = GenerationCapacity(
        "test", "v1", 100, 1, 1, lambda items: sum(len(item["excerpt"]) for item in items)
    )
    result = pack_ranked_evidence(project, data, ranking, capacity, 6).items
    assert result[0]["excerpt"] == "abcde"
    assert not result[0]["graph_paths"]


def test_retain_fitting_member_when_highest_ranked_single_chunk_exceeds_budget():
    from rpb.adapters.knowledge_query_evidence import pack_ranked_evidence
    from rpb.modules.knowledge.domain.evidence_budget import GenerationCapacity

    project, data, ranking = fixture()
    # The first-ranked chunk cannot fit, but the nested shorter excerpt can.
    a, b, c = data.chunks
    data.chunks = (RetrievalChunk(a.id, a.asset_id, "abcdefgh"), b, c)
    from uuid import UUID

    data.chunk_rows[UUID(a.id)]["end_offset"] = 8
    capacity = GenerationCapacity(
        "test", "v1", 100, 1, 1, lambda items: sum(len(item["excerpt"]) for item in items)
    )
    packed = pack_ranked_evidence(project, data, [ranking[0], ranking[2]], capacity, 5)
    assert packed.budget_limited
    assert len(packed.items) == 1
    assert packed.items[0]["excerpt"] == "defgh"
    assert packed.items[0]["graph_paths"] == []


def test_material_evidence_preserves_version_text_range_and_pinned_original():
    project, data, ranking = fixture()
    document = str(uuid4())
    for row in data.chunk_rows.values():
        row.update(source_kind="material_text", document_asset_id=document)
    item = evidence_candidates(project, data, ranking)[0].item
    ref = item["evidence"]
    assert (ref["asset_kind"], ref["document_asset_id"], ref["knowledge_version_id"]) == (
        "material",
        document,
        str(data.version),
    )
    assert item["excerpt"] == "abcdefgh"
    assert ref["locator"] == {"kind": "text_range", "start_offset": 0, "end_offset": 8}
    data.chunk_rows[next(iter(data.chunk_rows))]["document_asset_id"] = str(uuid4())
    with pytest.raises(ValueError, match="one pinned original"):
        evidence_candidates(project, data, ranking)


def test_text_hit_packs_when_an_authorized_graph_support_is_outside_text_results():
    from rpb.modules.knowledge.domain.retrieval import RetrievalNode, retrieve_graph

    project, data, _ = fixture()
    first, second, _ = data.chunks
    nodes = (
        RetrievalNode("n1", "concept", None, None, ("alias",)),
        RetrievalNode("n2", "concept", None, first.id, ()),
    )
    hits, _ = retrieve_graph("alias", data.chunks, [first.id], nodes, data.edges)
    (candidate,) = evidence_candidates(project, data, hits)
    assert candidate.item["excerpt"] == first.text
    assert candidate.paths == () and candidate.item["channels"] == ["vector"]
    assert second.id not in [hit.id for hit in hits]
