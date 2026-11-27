"""New structured reports seal and remain readable with their exact rule revision."""

# ruff: noqa: F811
import sqlalchemy as sa
from test_ingestion_preview import FakePort
from test_search_terms import subject  # noqa: F401
from test_table_publication_gate import table_run  # noqa: F401
from test_verified_table_construction import WholeSourceGraph, reviewed_source

from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.knowledge_build_tables import graph_extractions
from rpb.adapters.knowledge_query_reader import read_published_query
from rpb.adapters.knowledge_tables import heads
from rpb.adapters.search_terms import load
from rpb.modules.knowledge.domain.graph_partial import resolve_partial


def test_boundary_structured_reports_publish_and_replay(subject, table_run, tmp_path):
    _, _, _, app, engine, _ = subject
    _, text, raw, actor, project, _ = table_run
    source, _ = reviewed_source(text, raw, note=True)

    class Graph(WholeSourceGraph):
        def extract_with_report(self, config, model, secret, text, metadata, authorize):
            old = super().extract_with_report(config, model, secret, text, metadata, authorize)
            scopes = metadata.get("structure_scopes")
            return resolve_partial(
                text,
                old.report["proposal"],
                revision="partial-items-v5" if scopes is not None else "partial-items-v4",
                structure_scopes=scopes,
            )

    assert FirstPublicationWorker(
        app.state.run_store, tmp_path, FakePort, Graph(), table_source=source
    ).run_once()
    with engine.begin() as conn:
        version = conn.scalar(sa.select(heads.c.version_id))
        assert version is not None
        reports = conn.execute(sa.select(graph_extractions.c.validation_report)).scalars().all()
        assert any(r["revision"] == "partial-items-v5" for r in reports)
        p = app.state.run_store.terms.project(conn, actor, project)
        assert read_published_query(
            conn, ImmutableFileStore(tmp_path), p, actor, load(conn, p), version
        ).chunks
