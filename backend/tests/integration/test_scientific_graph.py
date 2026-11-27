# ruff: noqa: F811
"""Build and retrieve verified scientific claims from both endpoints."""

from uuid import UUID

import pytest
import sqlalchemy as sa
from test_ingestion_preview import FakePort, accepted_vector_run  # noqa: F401
from test_paper_deduplication import RepeatedPapers
from test_search_terms import subject  # noqa: F401

from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.knowledge_build_tables import graph_edges
from rpb.adapters.knowledge_query_evidence import evidence_candidates
from rpb.adapters.knowledge_query_reader import read_published_query
from rpb.adapters.knowledge_tables import heads
from rpb.adapters.search_terms import load
from rpb.modules.knowledge.domain.graph_mentions import resolve_mentions
from rpb.modules.knowledge.domain.retrieval import retrieve_graph


@pytest.mark.parametrize("corrupt", [False, True])
@pytest.mark.parametrize(
    "sentence,labels,mode,negative,speaker",
    [
        (
            "The CRLB is computed from the Fisher information matrix (FIM), which "
            "quantifies the sensitivity of the likelihood function to changes in the "
            "parameters of interest.",
            ("CRLB", "Fisher information matrix (FIM)"),
            "asserted",
            False,
            None,
        ),
        (
            "Yet, practical estimators only achieve the CRLB under idealized conditions.",
            ("practical estimators", "CRLB"),
            "necessary_only",
            False,
            None,
        ),
        (
            "Adorf reports that PSF fitting estimates flux only in isolated fields.",
            ("PSF fitting", "flux"),
            "necessary_only",
            False,
            "Adorf",
        ),
        (
            "PSF fitting does not estimate flux in saturated images.",
            ("PSF fitting", "flux"),
            "asserted",
            True,
            None,
        ),
    ],
)
def test_scientific_graph_roundtrip(
    corrupt, subject, request, monkeypatch, tmp_path, sentence, labels, mode, negative, speaker
):
    def raise_failure(*args):
        failure = args[7]
        raise failure.__context__ or failure

    monkeypatch.setattr("rpb.adapters.first_publication_worker.record_failure", raise_failure)
    from rpb.adapters import knowledge_graph_builder

    if corrupt:
        project_claim = knowledge_graph_builder.project_assertion

        def invert(*args):
            claim = project_claim(*args)
            return {**claim, "negative": not claim["negative"]} if claim else None

        monkeypatch.setattr(knowledge_graph_builder, "project_assertion", invert)
    search = RepeatedPapers.search

    def papers(self, *args):
        result = search(self, *args)
        for item in result["items"]:
            item["abstract"] = sentence
        return result

    monkeypatch.setattr(RepeatedPapers, "search", papers)
    actor, project, _, _ = request.getfixturevalue("accepted_vector_run")

    class Provider:
        def extract_with_report(self, config, model, secret, text, metadata, authorize, **kwargs):
            with authorize():
                return resolve_mentions(
                    text,
                    {
                        "entities": [
                            {"id": e, "kind": "concept", "label": label}
                            for e, label in zip(("a", "b"), labels)
                        ],
                        "mentions": [
                            {"entity_id": e, "id": "m" + e, "quote": label}
                            for e, label in zip(("a", "b"), labels)
                        ],
                        "claims": [
                            {
                                "source": "a",
                                "target": "b",
                                "source_mention": "ma",
                                "target_mention": "mb",
                                "predicate": "related_to",
                                "quote": sentence,
                            }
                        ],
                    },
                    mentions_all_kinds=True,
                )

    _, _, _, app, engine, _ = subject
    worker = FirstPublicationWorker(app.state.run_store, tmp_path, FakePort, Provider())
    if corrupt:
        with pytest.raises(ValueError, match="scientific assertion differs"):
            worker.run_once()
        with engine.connect() as conn:
            assert conn.scalar(sa.select(heads.c.version_id)) is None
        return
    assert worker.run_once()
    with engine.connect() as conn:
        version = conn.scalar(sa.select(heads.c.version_id))
        assert version
        p = app.state.run_store.terms.project(conn, actor, project)
        data = read_published_query(
            conn, ImmutableFileStore(tmp_path), p, actor, load(conn, p), version
        )
        ranking, _ = retrieve_graph(labels[1], data.chunks, [], data.nodes, data.edges)
        candidates = evidence_candidates(project, data, ranking)
        found = []
        for item in candidates:
            for path in item.paths:
                for edge in path["directed_edges"]:
                    claim = edge.get("scientific_assertion")
                    if claim:
                        found.append(claim)
                        assert (
                            claim["assertion_mode"],
                            claim["negative"],
                            claim["attributed_to"],
                        ) == (mode, negative, speaker)
                        (support,) = edge["supports"]
                        assert data.chunk_rows[UUID(support["chunk_id"])][
                            "text_revision_id"
                        ] == UUID(support["text_revision_id"])
                        assert (
                            item.item["excerpt"][support["start_offset"] : support["end_offset"]]
                            == sentence
                        )
        assert found
        with pytest.raises(sa.exc.DBAPIError, match="view members are immutable"):
            conn.execute(
                graph_edges.update()
                .where(
                    graph_edges.c.view_id == data.graph_view,
                    graph_edges.c.scientific_assertion.is_not(None),
                )
                .values(scientific_assertion={"negative": not negative})
            )
