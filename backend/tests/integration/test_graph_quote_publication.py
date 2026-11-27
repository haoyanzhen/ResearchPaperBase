"""Exact quotation provider through real isolated construction persistence."""
# ruff: noqa: F811

import json

import pytest
import sqlalchemy as sa
from test_ingestion_preview import FakePort, accepted_vector_run  # noqa: F401
from test_search_terms import subject  # noqa: F401

from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.graph_extraction_provider import GraphExtractionProvider
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.knowledge_build_tables import (
    chunks,
    graph_extractions,
    graph_supports,
    graph_views,
)
from rpb.adapters.knowledge_tables import heads, versions
from rpb.adapters.run_tables import runs


@pytest.mark.parametrize(
    "mode",
    ["complete", "all_rejected", "partial", "malformed", "truncated", "json_mode_unsupported"],
)
def test_exact_quote_provider_publishes_only_fully_supported_graph(
    subject, accepted_vector_run, tmp_path, mode
):
    client, _, root, app, engine, _ = subject
    app.state.research_store.files = ImmutableFileStore(tmp_path)
    calls = []

    class HTTP:
        def request(self, base, path, secret, protocol, api_version, body, timeout, authorize):
            with authorize():
                assert protocol == "openai_chat"
                text = json.loads(body["messages"][0]["content"].split("Input: ", 1)[1])["text"]
                calls.append(text)
                assert body["response_format"] == {"type": "json_object"}
                if mode == "json_mode_unsupported":
                    from rpb.adapters.llm_provider import ProviderFailure

                    raise ProviderFailure("CONFIG_CONNECTION_FAILED")
                label = text.split()[0]
                proposal = {
                    "entities": [
                        {
                            "kind": "concept",
                            "label": "ABSENT-QUOTE" if mode == "all_rejected" else label,
                            "suffix": text[len(label) :],
                        }
                    ],
                    "claims": [
                        {"source": "chunk", "target": 0, "predicate": "mentions", "quote": text}
                    ],
                }
                if mode == "partial":
                    proposal["entities"].insert(0, {"kind": "method", "label": "ABSENT-QUOTE"})
                    proposal["claims"][0]["target"] = 1
                    proposal["claims"].append(
                        {"source": "asset", "target": 0, "predicate": "uses_method", "quote": text}
                    )
                    proposal["claims"].append(
                        {"source": "asset", "target": 1, "predicate": "uses_method", "quote": text}
                    )
                # Native new contract, preserving the same success/rejection/failure scenarios.
                old_entities = proposal["entities"]
                proposal["mentions"] = [
                    {
                        "id": f"m{i}",
                        "entity_id": f"e{i}",
                        "quote": e["label"],
                        **{k: v for k, v in e.items() if k in {"prefix", "suffix"}},
                    }
                    for i, e in enumerate(old_entities)
                ]
                proposal["entities"] = [
                    {"id": f"e{i}", "kind": e["kind"], "label": e["label"]}
                    for i, e in enumerate(old_entities)
                ]
                for c in proposal["claims"]:
                    c["target_mention"] = f"m{c['target']}"
                    c["target"] = f"e{c['target']}"
                content = "not-json" if mode == "malformed" else json.dumps(proposal)
                return {
                    "choices": [
                        {
                            "finish_reason": "length" if mode == "truncated" else "stop",
                            "message": {"content": content},
                        }
                    ]
                }

    worker = FirstPublicationWorker(
        app.state.run_store, tmp_path, FakePort, GraphExtractionProvider(HTTP())
    )
    assert worker.run_once() and calls
    with engine.connect() as conn:
        run = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == accepted_vector_run[2]))
        if mode in {"all_rejected", "malformed", "truncated", "json_mode_unsupported"}:
            if mode == "json_mode_unsupported":
                assert len(calls) == 1
            assert run["status"] == "failed"
            if mode == "all_rejected":
                report = run["graph_build_claim"]["validation_report"]
                assert report["status"] == "failed" and report["accepted_entities"] == 0
                assert "proposal" not in report
                assert run["graph_build_claim"]["validation_chunk_id"]
            for table in (versions, heads, graph_views, graph_supports):
                assert conn.scalar(sa.select(sa.func.count()).select_from(table)) == 0
        else:
            assert run["status"] == "succeeded"
            assert conn.scalar(sa.select(sa.func.count()).select_from(versions)) == 1
            assert conn.scalar(sa.select(heads.c.version_id)) is not None
            supports = (
                conn.execute(
                    sa.select(
                        graph_supports.c.start_offset,
                        graph_supports.c.end_offset,
                        chunks.c.start_offset.label("chunk_start"),
                        chunks.c.end_offset.label("chunk_end"),
                    )
                    .join(chunks, graph_supports.c.chunk_id == chunks.c.id)
                    .where(graph_supports.c.kind == "text")
                )
                .mappings()
                .all()
            )
            assert supports
            assert all(
                s["start_offset"] == s["chunk_start"] and s["end_offset"] == s["chunk_end"]
                for s in supports
            )

    if mode in {"complete", "partial"}:
        with engine.connect() as conn:
            version = conn.scalar(sa.select(heads.c.version_id))
            reports = conn.execute(sa.select(graph_extractions.c.validation_report)).scalars().all()
        assert reports and all(r["status"] == mode for r in reports)
        response = client.get(root + "/graph", params={"knowledge_version_id": str(version)})
        assert response.status_code == 200, response.text
        quality = response.json()["data"]["quality"]
        assert quality["status"] == mode
        assert quality["affected_chunks"] == (len(reports) if mode == "partial" else 0)
        if mode == "partial":
            assert quality["rejected_entities"] == len(reports)
            assert quality["rejected_claims"] == 2 * len(reports)
            assert quality["accepted_entities"] == quality["accepted_claims"] == len(reports)
            assert all(
                any(
                    x["kind"] == "claim" and x["index"] == 1 and x["reason"] == "rejected_mention"
                    for x in r["rejected"]
                )
                for r in reports
            )
        with pytest.raises(sa.exc.DBAPIError):
            with engine.begin() as conn:
                conn.execute(graph_extractions.update().values(validation_report={}))


@pytest.mark.parametrize("override", [None, 180])
def test_graph_transport_timeout_frozen_per_run(subject, request, monkeypatch, tmp_path, override):
    import test_paper_deduplication as prepared
    from test_paper_analysis import Generated

    client, _, root, app, engine, _ = subject
    setup = prepared.setup
    generate = Generated.generate
    analysis_timeouts = []

    def start(project):
        body, term = setup(project)
        if override is not None:
            body["graph_timeout_seconds"] = override
        return body, term

    def observed_analysis(self, config, *args):
        analysis_timeouts.append(config["timeout_seconds"])
        return generate(self, config, *args)

    monkeypatch.setattr(prepared, "setup", start)
    monkeypatch.setattr(Generated, "generate", observed_analysis)
    _, _, run_id, accepted = request.getfixturevalue("accepted_vector_run")
    frozen = client.get(f"{root}/construction-runs/{run_id}").json()["data"]["config_snapshot"]
    assert frozen == accepted["ingestion_confirmation"]["config_snapshot"]
    assert frozen.get("graph_timeout_seconds") == override
    assert "graph_timeout_seconds" not in frozen["parameters"]
    ordinary_timeout = accepted["model_config"]["timeout_seconds"]
    assert analysis_timeouts == [ordinary_timeout] and ordinary_timeout != 180
    observed = []

    class HTTP:
        def request(self, base, path, secret, protocol, api_version, body, timeout, authorize):
            with authorize():
                assert "graph_timeout_seconds" not in body and "timeout_seconds" not in body
                observed.append(timeout)
                return {"choices": [{"finish_reason": "length", "message": {"content": "{"}}]}

    assert FirstPublicationWorker(
        app.state.run_store, tmp_path, FakePort, GraphExtractionProvider(HTTP())
    ).run_once()
    assert observed and set(observed) == {override or ordinary_timeout}
    with engine.connect() as conn:
        saved = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == run_id))
        assert saved["model_config"]["timeout_seconds"] == ordinary_timeout
        assert saved["config_snapshot"] == frozen and saved["status"] == "failed"
        assert conn.scalar(sa.select(sa.func.count()).select_from(versions)) == 0


@pytest.mark.parametrize("drop_audit", [False, True])
def test_evidence_row_strategy_freezes_and_replays_in_publication(
    subject, request, monkeypatch, tmp_path, drop_audit
):
    import test_paper_deduplication as prepared

    client, _, root, app, engine, _ = subject
    start = prepared.setup

    def selected(project):
        body, term = start(project)
        return body | {"graph_extraction_strategy": "evidence-first-v2"}, term

    monkeypatch.setattr(prepared, "setup", selected)
    _, _, run_id, _ = request.getfixturevalue("accepted_vector_run")
    frozen = client.get(f"{root}/construction-runs/{run_id}").json()["data"]["config_snapshot"]
    assert frozen["graph_extraction_strategy"] == "evidence-first-v2"

    class HTTP:
        def request(self, base, path, secret, protocol, api_version, body, timeout, authorize):
            with authorize():
                assert body["response_format"]["type"] == "json_schema"
                data = json.loads(body["messages"][0]["content"].split("Input: ", 1)[1])
                assert data["metadata"]["graph_extraction_strategy"] == "evidence-first-v2"
                text = data["text"]
                row = {
                    "quote": text,
                    "predicate": "mentions",
                    "source": "",
                    "source_kind": "chunk",
                    "target": text.split()[0],
                    "target_kind": "concept",
                    "target_suffix": text[len(text.split()[0]) :],
                }
                return {
                    "choices": [
                        {
                            "message": {"content": json.dumps({"rows": [row, row]})},
                            "finish_reason": "stop",
                        }
                    ]
                }

    class Audited(GraphExtractionProvider):
        def extract_with_report(self, *args, **kwargs):
            result = super().extract_with_report(*args, **kwargs)
            if drop_audit:
                del result.report["evidence_row_normalization"]
            return result

    assert FirstPublicationWorker(
        app.state.run_store, tmp_path, FakePort, Audited(HTTP())
    ).run_once()
    with engine.connect() as conn:
        saved = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == run_id))
        head = conn.scalar(sa.select(heads.c.version_id))
        assert saved["status"] == ("failed" if drop_audit else "succeeded")
        assert (head is None) == drop_audit
        if not drop_audit:
            assert (
                saved["vector_build"]["profile"]["extractor_prompt_revision"]
                == "single-slice-evidence-first-v2"
            )
            reports = list(conn.scalars(sa.select(graph_extractions.c.validation_report)))
            assert reports and all(
                r["evidence_row_normalization"]["duplicates_removed"] == 1
                and r["accepted_claims"] == 1
                for r in reports
            )


def test_frozen_native_profile_rejects_orphan_mention_node_after_empty_extractions(
    subject, accepted_vector_run, monkeypatch, tmp_path
):
    from uuid import uuid4

    from rpb.adapters import knowledge_graph_builder
    from rpb.adapters.knowledge_build_tables import graph_nodes

    _, _, _, app, engine, _ = subject
    seal = knowledge_graph_builder.seal_graph_view
    injected = []

    def orphan_before_seal(conn, project, view, *args, **kwargs):
        node_id = uuid4()
        injected.append(node_id)
        conn.execute(
            graph_nodes.insert().values(
                project_id=project,
                view_id=view,
                id=node_id,
                kind="concept",
                identity_key="mention-entity:unwitnessed",
            )
        )
        return seal(conn, project, view, *args, **kwargs)

    monkeypatch.setattr(knowledge_graph_builder, "seal_graph_view", orphan_before_seal)

    class Empty:
        def request(self, *args):
            with args[-1]():
                return {
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": {"content": '{"entities":[],"mentions":[],"claims":[]}'},
                        }
                    ]
                }

    assert FirstPublicationWorker(
        app.state.run_store, tmp_path, FakePort, GraphExtractionProvider(Empty())
    ).run_once()
    assert len(injected) == 1
    with engine.connect() as conn:
        run = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == accepted_vector_run[2]))
        assert run["status"] == "failed"
        assert conn.scalar(sa.select(sa.func.count()).select_from(graph_nodes)) == 0
        assert conn.scalar(sa.select(sa.func.count()).select_from(versions)) == 0
        assert conn.scalar(sa.select(heads.c.version_id)) is None
