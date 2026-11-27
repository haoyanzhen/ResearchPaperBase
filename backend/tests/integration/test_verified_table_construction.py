"""Host-installed reviewed fixture through real isolated construction/readback."""

# ruff: noqa: F811
import hashlib
import json
from dataclasses import replace
from pathlib import Path

import sqlalchemy as sa
from test_ingestion_preview import FakePort
from test_search_terms import subject  # noqa: F401
from test_table_publication_gate import table_run  # noqa: F401

from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.knowledge_build_tables import chunks, graph_extractions, vector_members
from rpb.adapters.knowledge_query_evidence import evidence_candidates
from rpb.adapters.knowledge_query_reader import read_published_query
from rpb.adapters.knowledge_table_storage import table_manifests
from rpb.adapters.knowledge_tables import versions
from rpb.adapters.reviewed_table_source import ReviewedTableSource
from rpb.adapters.run_tables import runs
from rpb.adapters.search_terms import load
from rpb.modules.knowledge.domain.graph_partial import STRUCTURED_REVISION, resolve_partial
from rpb.modules.knowledge.domain.retrieval import RankedChunk
from rpb.modules.knowledge.domain.table_manifest import TableManifest, freeze_manifest
from rpb.modules.knowledge.domain.table_notes import TableNoteReference
from rpb.modules.knowledge.domain.table_structure import TableBlock, TableRegion


def reviewed_source(text, raw, *, note=False):
    fixture = json.loads(
        (Path(__file__).parents[1] / "fixtures/graph-table-failure.json").read_text()
    )
    tables = tuple(
        TableBlock(
            **{
                **t,
                "regions": tuple(TableRegion(**r) for r in t["regions"]),
                "text_revision": "reviewed-fixture",
            }
        )
        for t in fixture["tables"]
    )
    if note:
        t = tables[0]
        ref = TableNoteReference(
            "external-note",
            0,
            35,
            t.source_digest,
            "reviewed-fixture",
            t.start,
            t.start + 10,
            "controlled-fixture-association",
        )
        tables = (replace(t, notes=(ref,)), *tables[1:])
    manifest = TableManifest(
        hashlib.sha256(raw).hexdigest(),
        hashlib.sha256(text.encode()).hexdigest(),
        "reviewed-fixture",
        "test-reviewed-v1",
        tables,
    )
    body, digest = freeze_manifest(text, manifest)
    bundle = json.dumps(
        dict(revision="reviewed-corpus-tables-v1", documents=[dict(manifest=body, digest=digest)])
    ).encode()
    return ReviewedTableSource(bundle, expected_digest=hashlib.sha256(bundle).hexdigest()), tables


class WholeSourceGraph:
    def __init__(self):
        self.inputs = []

    def extract_with_report(self, config, model, secret, text, metadata, authorize):
        with authorize():
            self.inputs.append((text, metadata))
            scopes = metadata.get("structure_scopes")
            proposal = {"entities": [], "claims": []}
            if scopes:
                # Exact short scope where possible; empty table reports remain legitimate.
                for identity, (start, end) in scopes.items():
                    if len(text[start:end]) <= 80 and text[start:end].strip():
                        proposal["entities"] = [
                            dict(kind="concept", label=text[start:end], structure_id=identity)
                        ]
                        proposal["claims"] = [
                            dict(
                                source="chunk",
                                target=0,
                                predicate="mentions",
                                quote=text[start:end],
                                structure_id=identity,
                            )
                        ]
                        break
            return resolve_partial(
                text,
                proposal,
                **({"revision": STRUCTURED_REVISION, "structure_scopes": scopes} if scopes else {}),
            )


def test_verified_source_constructs_whole_graph_ranges_and_same_version_evidence(
    subject, table_run, tmp_path, monkeypatch
):
    client, _, root, app, engine, _ = subject
    _, text, raw, actor, project, run_id = table_run
    source, tables = reviewed_source(text, raw, note=True)
    provider = WholeSourceGraph()
    import rpb.adapters.first_publication_worker as worker_module

    failures = []
    original = worker_module.record_failure

    def record(*args, **kwargs):
        failures.append(args[-1])
        return original(*args, **kwargs)

    monkeypatch.setattr(worker_module, "record_failure", record)
    assert FirstPublicationWorker(
        app.state.run_store, tmp_path, FakePort, provider, table_source=source
    ).run_once()
    with engine.connect() as conn:
        run = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == run_id))
        assert run["status"] == "succeeded", [(type(f).__name__, str(f)) for f in failures]
        version = conn.scalar(sa.select(versions.c.id))
        assert conn.scalar(sa.select(sa.func.count()).select_from(table_manifests)) == 1
        assert conn.scalar(sa.select(sa.func.count()).select_from(vector_members)) != conn.scalar(
            sa.select(sa.func.count()).select_from(graph_extractions)
        )
        graph_roots = list(
            conn.execute(
                sa.select(chunks).where(chunks.c.table_structure["role"].astext == "graph_source")
            ).mappings()
        )
        assert len(graph_roots) == 4
        project_row = app.state.run_store.terms.project(conn, actor, project)
        data = read_published_query(
            conn, ImmutableFileStore(tmp_path), project_row, actor, load(conn, project_row), version
        )
        first = next(
            row for row in graph_roots if row["table_structure"]["structure_id"] == tables[0].id
        )
        candidates = evidence_candidates(
            project, data, [RankedChunk(str(first["id"]), 1.0, ("vector",), ())]
        )
        assert {candidate.item["excerpt"] for candidate in candidates} == {
            text[tables[0].start : tables[0].end],
            text[:35],
        }
        by_excerpt = {c.item["excerpt"]: c.item for c in candidates}
        assert by_excerpt[text[:35]]["citation_cell_ranges"] == [[0, 35]]
        body = by_excerpt[text[tables[0].start : tables[0].end]]
        assert body["citation_structure"] == "table"
        assert body["citation_cell_ranges"] == [
            [r.start - tables[0].start, r.end - tables[0].start]
            for r in tables[0].regions
            if r.kind in {"cell", "title", "caption", "note"}
        ]
        assert len(candidates) == 2 and all(candidate.required_ids for candidate in candidates)
        assert all(
            candidate.item["evidence"]["knowledge_version_id"] == str(version)
            for candidate in candidates
        )
        from rpb.adapters.knowledge_build_tables import graph_supports

        note = next(
            row for row in graph_roots if row["table_structure"]["structure_id"] == "external-note"
        )
        assert (
            conn.scalar(
                sa.select(sa.func.count())
                .select_from(graph_supports)
                .where(graph_supports.c.chunk_id == note["id"])
            )
            > 0
        )
    for table in tables:
        assert sum(value == text[table.start : table.end] for value, _ in provider.inputs) == 1
    assert any(meta.get("associated_ranges") for _, meta in provider.inputs)
    app.state.research_store.files = ImmutableFileStore(tmp_path)
    assert (
        client.get(root + "/graph", params={"knowledge_version_id": str(version)}).status_code
        == 200
    )


def test_query_revalidates_table_manifest_per_authorized_read(
    subject, table_run, tmp_path, monkeypatch
):
    import pytest

    from rpb.adapters import knowledge_table_links
    from rpb.modules.account_config.application.ports import AccountError

    _, _, _, app, engine, _ = subject
    _, text, raw, actor, project, _ = table_run
    source, _ = reviewed_source(text, raw, note=True)
    assert FirstPublicationWorker(
        app.state.run_store, tmp_path, FakePort, WholeSourceGraph(), table_source=source
    ).run_once()
    reads = []
    original = knowledge_table_links.read_table_manifest

    def counted(*args, **kwargs):
        reads.append(args[2])
        return original(*args, **kwargs)

    monkeypatch.setattr(knowledge_table_links, "read_table_manifest", counted)
    with engine.begin() as conn:
        version = conn.scalar(sa.select(versions.c.id))
        project_row = app.state.run_store.terms.project(conn, actor, project)

        def query():
            return read_published_query(
                conn,
                ImmutableFileStore(tmp_path),
                project_row,
                actor,
                load(conn, project_row),
                version,
            )

        first = query()
        assert len(first.chunk_rows) > 1 and len(reads) == 1
        second = query()
        assert first.chunk_rows == second.chunk_rows and first.scope == second.scope
        assert reads == reads[:1] * 2
        body = dict(conn.scalar(sa.select(table_manifests.c.body)), verifier_revision="tampered")
        conn.execute(table_manifests.update().values(body=body))
        with pytest.raises(AccountError) as refusal:
            query()
        assert refusal.value.code == "STORAGE_FILE_UNAVAILABLE"
        assert reads == reads[:1] * 3


def test_evidence_first_table_manifest_seals_and_reads_prose_audits(
    subject, request, monkeypatch, tmp_path
):
    import test_paper_deduplication as prepared

    from rpb.adapters.graph_extraction_provider import GraphExtractionProvider

    setup = prepared.setup

    def selected(project):
        body, term = setup(project)
        return body | {"graph_extraction_strategy": "evidence-first-v2"}, term

    monkeypatch.setattr(prepared, "setup", selected)
    client, _, root, app, engine, _ = subject
    _, text, raw, _, _, run_id = request.getfixturevalue("table_run")
    source, _ = reviewed_source(text, raw, note=True)

    class HTTP:
        def request(self, base, path, secret, protocol, api_version, body, timeout, authorize):
            with authorize():
                result = (
                    {"rows": []}
                    if body.get("response_format", {}).get("type") == "json_schema"
                    else {"entities": [], "mentions": [], "claims": []}
                )
                return {
                    "choices": [
                        {"message": {"content": json.dumps(result)}, "finish_reason": "stop"}
                    ]
                }

    assert FirstPublicationWorker(
        app.state.run_store,
        tmp_path,
        FakePort,
        GraphExtractionProvider(HTTP()),
        table_source=source,
    ).run_once()
    with engine.connect() as conn:
        saved = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == run_id))
        assert saved["status"] == "succeeded", saved.get("failure")
        version = conn.scalar(sa.select(versions.c.id))
        reports = conn.execute(
            sa.select(chunks.c.table_structure, graph_extractions.c.validation_report).select_from(
                graph_extractions.join(chunks, graph_extractions.c.chunk_id == chunks.c.id)
            )
        ).all()
        assert {
            (binding["role"], "evidence_row_normalization" in report) for binding, report in reports
        } == {("prose", True), ("graph_source", False)}
    app.state.research_store.files = ImmutableFileStore(tmp_path)
    assert (
        client.get(root + "/graph", params={"knowledge_version_id": str(version)}).status_code
        == 200
    )
