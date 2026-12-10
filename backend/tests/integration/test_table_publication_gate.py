"""Real isolated persistence: uncertain tables cannot publish or trigger models."""

# ruff: noqa: F811
import json
from io import BytesIO
from pathlib import Path
from uuid import UUID

import pytest
import sqlalchemy as sa
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject
from test_construction_runs import setup
from test_ingestion_preview import accepted_vector_run  # noqa: F401
from test_material_analysis import MANUAL, candidate, setup_txt, view
from test_paper_analysis import Generated, generate, manual
from test_paper_deduplication import candidates
from test_paper_processing import Prepared, confirm, confirmed_score, pdf
from test_paper_screening import classify
from test_pdf_material import material_pdf_file
from test_search_terms import post, subject  # noqa: F401

from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.ingestion_confirmation import accept_locked
from rpb.adapters.knowledge_build_tables import chunks, embeddings, graph_views, vector_views
from rpb.adapters.knowledge_paper_tables import objects
from rpb.adapters.knowledge_tables import heads, versions
from rpb.adapters.paper_analysis_worker import AnalysisWorker
from rpb.adapters.paper_processing import ProcessingWorker
from rpb.adapters.run_tables import runs, slots


@pytest.fixture
def table_run(subject):
    fixture = json.loads(
        (Path(__file__).resolve().parents[1] / "fixtures/graph-table-failure.json").read_text()
    )
    text = fixture["text"]
    return prepare_table_run(subject, text, pdf())


def prepare_table_run(subject, text, raw):
    client, headers, root, app, engine, _ = subject
    url = confirmed_score(subject)
    assert confirm(client, headers, url)[0].status_code == 200

    class FullText(Prepared):
        def prepare(self, sources, authorize):
            return {
                **super().prepare(sources, authorize),
                "raw": raw,
                "text": text,
                "kind": "full_text",
                "segments": [{"page": 18, "start_offset": 0, "end_offset": len(text)}],
            }

    assert ProcessingWorker(app.state.run_store, FullText()).run_once()
    assert confirm(client, headers, url)[0].status_code == 200
    candidate = candidates(client, url)[0]
    classify(client, headers, root, candidate["processing"]["basis"]["document_asset_id"])
    assert generate(client, headers, url).status_code == 202
    assert AnalysisWorker(app.state.run_store, Generated()).run_once()
    assert confirm(client, headers, url)[0].status_code == 200
    wait = client.get(url + "/ingestion-preview").json()["data"]["waiting_item"]
    proof = wait["confirmation"]
    body = {k: proof[k] for k in ["subject_revision", "candidate_revision", "confirmation_token"]}
    body.update(
        waiting_item_id=wait["id"], expected_revision=wait["revision"], acknowledged_risk_ids=[]
    )
    with engine.connect() as conn:
        before = conn.scalar(sa.select(runs.c.payload))
    actor, project, identity = (UUID(before[k]) for k in ("owner_id", "project_id", "id"))
    with engine.begin() as conn:
        accept_locked(conn, app.state.run_store, actor, project, identity, body)
    return url, text, raw, actor, project, identity


def test_pdf_material_table_diagnostics_bind_original_pdf(subject, tmp_path):
    c, h, root, app, engine, _ = subject
    config, _ = setup(subject)
    writer = PdfWriter(clone_from=BytesIO(material_pdf_file("Table 1: Calibration readings.")))
    page = writer.pages[0]
    contents = DecodedStreamObject()
    contents.set_data(
        page.get_contents().get_data()
        + b"\n72 700 m 270 700 l 72 670 m 270 670 l 72 640 m 270 640 l "
        + b"72 640 m 72 700 l 170 640 m 170 700 l 270 640 m 270 700 l S\n"
        + b"BT /F1 12 Tf 80 680 Td (Condition) Tj 100 0 Td (Reading) Tj ET\n"
        + b"BT /F1 12 Tf 80 650 Td (Cold) Tj 100 0 Td (42) Tj ET"
    )
    page.replace_contents(contents)
    raw = BytesIO()
    writer.write(raw)
    store = app.state.run_store

    def never_embed(*args):
        pytest.fail("An unverified table may not trigger embedding")

    publisher = FirstPublicationWorker(store, tmp_path, never_embed, object())
    url, _, _ = setup_txt(
        c, h, root, store, engine, config["model_selection"], extension="pdf", raw=raw.getvalue()
    )
    assert confirm(c, h, url)[0].status_code == 200
    assert manual(c, h, url, MANUAL, candidate(c, url)).status_code == 200
    for _ in range(2):
        response, *_ = confirm(c, h, url)
        assert response.status_code == 200, response.text

    assert publisher.run_once()
    failed = view(c, url)
    assert failed["status"] == "failed"
    assert view(c, root)["default_knowledge_version_id"] is None
    with engine.connect() as conn:
        run = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == UUID(failed["id"])))
        (asset,) = run["table_structure_review"]["assets"]
        source = asset["layout_source"]
        assert source["publication_allowed"] is False
        assert source["text_revision"] == asset["text_revision_id"]
        assert source["text_digest"] == asset["source_digest"]
        assert source["pages_scanned"] == 1
        assert any(
            item["strategy"] == "lines"
            and item["rows"] == [["Condition", "Reading"], ["Cold", "42"]]
            for item in source["layout_candidates"]
        )


def test_unverified_table_keeps_source_and_diagnostics_without_model_or_publication(
    subject, table_run, tmp_path
):
    client, _, _, app, engine, _ = subject
    url, text, raw, actor, project, identity = table_run

    def never_embed(*args, **kwargs):
        pytest.fail("Pending table must block before embedding dispatch")

    class NeverGraph:
        def extract(self, *args, **kwargs):
            pytest.fail("Pending table must block graph dispatch")

    worker = FirstPublicationWorker(app.state.run_store, tmp_path, never_embed, NeverGraph())
    assert worker.run_once()
    assert not worker.run_once(), "failed review must not redispatch automatically"
    with engine.connect() as conn:
        run = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == identity))
        assert run["status"] == "failed" and run["phase"] == "knowledge_build"
        review = run["table_structure_review"]
        assert review["status"] == "pending" and len(review["assets"]) == 1
        assert len(review["assets"][0]["candidates"]) == 3
        assert run["vector_build_claim"]["state"] == "failed"
        assert not run.get("temporary_cleanup")
        assert (
            conn.scalar(sa.select(slots.c.occupant_run_id).where(slots.c.project_id == project))
            is None
        )
        for table in [heads, versions, chunks, embeddings, vector_views, graph_views]:
            assert conn.scalar(sa.select(sa.func.count()).select_from(table)) == 0
        stored = list(conn.execute(sa.select(objects)).mappings())
    files = ImmutableFileStore(tmp_path)
    assert any(
        row["kind"] == "text"
        and files.read(project, row["attempt_id"], row["id"], row["sha256"]).decode() == text
        for row in stored
    )
    assert any(
        row["kind"] == "file"
        and files.read(project, row["attempt_id"], row["id"], row["sha256"]) == raw
        for row in stored
    )
    response = client.get(url)
    assert response.status_code == 200, response.text
    summary = response.json()["data"]["steps"][0]["result_summary"]["table_structure_review"]
    assert summary == {"status": "pending", "affected_asset_count": 1, "candidate_count": 3}
    assert "source_digest" not in json.dumps(summary) and "Table 6" not in json.dumps(summary)


@pytest.mark.parametrize("change", ["claim", "lease", "authority"])
@pytest.mark.parametrize("moment", ["before_source", "after_source"])
def test_pending_diagnostic_cannot_write_after_execution_fence_changes(
    subject, table_run, tmp_path, monkeypatch, change, moment
):
    from datetime import UTC, datetime, timedelta
    from uuid import uuid4

    from rpb.adapters import knowledge_vector_builder as builder
    from rpb.adapters.knowledge_build_failure import BuildClaimChanged
    from rpb.adapters.project import projects
    from rpb.modules.knowledge.domain.table_review import TableReviewRequired

    _, _, _, app, engine, _ = subject
    _, _, _, actor, project, identity = table_run
    original = builder.require_no_unverified_tables

    def mutate():
        with engine.begin() as conn:
            run = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == identity))
            if change == "claim":
                run["vector_build_claim"]["id"] = str(uuid4())
            elif change == "lease":
                run["lease_until"] = (datetime.now(UTC) - timedelta(seconds=1)).isoformat()
            else:
                conn.execute(
                    projects.update()
                    .where(projects.c.id == project)
                    .values(authority_epoch=projects.c.authority_epoch + 1)
                )
            conn.execute(runs.update().where(runs.c.id == identity).values(payload=run))

    if moment == "before_source":

        def race(materials):
            mutate()
            original(materials)

        monkeypatch.setattr(builder, "require_no_unverified_tables", race)
    else:
        from contextlib import contextmanager

        original_enrich = builder.enrich_pending_review

        def enrich(*args):
            original_permit = args[-1]
            calls = 0

            @contextmanager
            def late_permit():
                nonlocal calls
                calls += 1
                with original_permit():
                    yield
                if calls == 1:
                    # Real commit after parsing releases its dispatch guard,
                    # before the late result is checked or persisted.
                    mutate()

            return original_enrich(*args[:-1], late_permit)

        monkeypatch.setattr(builder, "enrich_pending_review", enrich)
    with engine.connect() as conn:
        before = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == identity))
    with pytest.raises((TableReviewRequired, BuildClaimChanged)):
        builder.build_vector_view(
            app.state.run_store,
            tmp_path,
            actor,
            project,
            identity,
            UUID(before["attempt_id"]),
            lambda *a: pytest.fail("unexpected model dispatch"),
        )
    with engine.connect() as conn:
        after = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == identity))
        assert "table_structure_review" not in after
        assert after["status"] == ("cancelled" if change == "authority" else "running")
        assert (
            after["vector_build_claim"]["state"]
            == ({"lease": "unknown", "authority": "cancelled", "claim": "running"}[change])
        )
        assert conn.scalar(sa.select(sa.func.count()).select_from(versions)) == 0


def test_pending_new_run_preserves_published_baseline(
    subject, accepted_vector_run, tmp_path, monkeypatch
):
    from test_incremental_vector_view import EmptyGraph, published_baseline_and_second_run

    _, _, _, app, engine, _ = subject
    from test_construction_runs import Papers

    original = Papers.search

    def table_source(self, *args, **kwargs):
        result = original(self, *args, **kwargs)
        for item in result["items"]:
            item["abstract"] += "\nTable 1: Unverified structure\nA B\n1 2"
        return result

    monkeypatch.setattr(Papers, "search", table_source)
    base, manifest, second = published_baseline_and_second_run(
        subject, accepted_vector_run, tmp_path, EmptyGraph(), graph_mode="rebuild"
    )
    identity, project = UUID(second["id"]), UUID(second["project_id"])
    with engine.connect() as conn:
        before = {
            t.name: conn.scalar(sa.select(sa.func.count()).select_from(t))
            for t in [chunks, embeddings, vector_views, graph_views]
        }
    worker = FirstPublicationWorker(
        app.state.run_store,
        tmp_path,
        lambda *a: pytest.fail("pending table must not embed"),
        EmptyGraph(),
    )
    assert worker.run_once()
    with engine.connect() as conn:
        run = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == identity))
        assert run["status"] == "failed"
        assert run["table_structure_review"]["status"] == "pending"
        assert (
            conn.scalar(sa.select(heads.c.version_id).where(heads.c.project_id == project)) == base
        )
        assert conn.scalar(sa.select(versions.c.manifest).where(versions.c.id == base)) == manifest
        assert conn.scalar(sa.select(sa.func.count()).select_from(versions)) == 1
        for t in [chunks, embeddings, vector_views, graph_views]:
            assert conn.scalar(sa.select(sa.func.count()).select_from(t)) == before[t.name]


@pytest.mark.parametrize("result_kind", ["pending", "source_failure", "audit_limit"])
def test_formal_build_persists_bound_layout_diagnostics_without_release(
    subject, table_run, tmp_path, monkeypatch, result_kind
):
    import hashlib

    from rpb.adapters import knowledge_table_diagnostics as diagnostics

    _, _, _, app, engine, _ = subject
    _, text, raw, _, project, identity = table_run
    calls = []

    def inspect(data, canonical, pages, *, text_revision):
        assert data == raw and canonical == text
        assert pages == [dict(page=18, start=0, end=len(text))]
        calls.append(text_revision)
        if result_kind == "source_failure":
            return dict(status="pending", publication_allowed=False, reason="layout_source_failed")
        return dict(
            status="pending",
            publication_allowed=False,
            pdf_digest=hashlib.sha256(raw).hexdigest(),
            text_digest=hashlib.sha256(text.encode()).hexdigest(),
            text_revision=text_revision,
            layout_candidates=[dict(status="pending", rows=[["a" * 1000]])],
        )

    monkeypatch.setattr(diagnostics, "inspect_isolated_tables", inspect)
    if result_kind == "audit_limit":
        monkeypatch.setattr(diagnostics, "AUDIT_LIMIT", 200)
    worker = FirstPublicationWorker(
        app.state.run_store,
        tmp_path,
        lambda *a: pytest.fail("pending source must not embed"),
        object(),
    )
    assert worker.run_once()
    assert len(calls) == 1
    with engine.connect() as conn:
        run = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == identity))
        assert run["status"] == "failed"
        audit = run["table_structure_review"]["assets"][0]
        report = audit["layout_source"]
        assert report["publication_allowed"] is False and report["status"] == "pending"
        if result_kind == "pending":
            assert report["text_revision"] == audit["text_revision_id"] == calls[0]
            assert report["text_digest"] == audit["source_digest"]
            assert report["pdf_digest"] == hashlib.sha256(raw).hexdigest()
        elif result_kind == "audit_limit":
            assert report["reason"] == "layout_diagnostic_budget_exceeded"
            assert len(json.dumps(report).encode()) <= 200
        else:
            assert report["reason"] == "layout_source_failed"
        assert conn.scalar(sa.select(sa.func.count()).select_from(versions)) == 0
        assert (
            conn.scalar(sa.select(slots.c.occupant_run_id).where(slots.c.project_id == project))
            is None
        )
