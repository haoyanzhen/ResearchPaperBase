"""Correction audit must survive failures and remain fenced before each dispatch."""

# ruff: noqa: F811
import copy
import json

import pytest
import sqlalchemy as sa
from test_ingestion_preview import FakePort, accepted_vector_run  # noqa: F401
from test_search_terms import subject  # noqa: F401

from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.graph_extraction_provider import GraphExtractionProvider
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.knowledge_build_tables import graph_extractions, graph_views
from rpb.adapters.knowledge_tables import heads, versions
from rpb.adapters.run_tables import runs


@pytest.fixture(autouse=True)
def repeated_source(monkeypatch):
    from test_paper_deduplication import RepeatedPapers

    original = RepeatedPapers.search

    def search(self, *args):
        result = original(self, *args)
        for item in result["items"]:
            item["abstract"] += " old Alpha; new Alpha"
        return result

    monkeypatch.setattr(RepeatedPapers, "search", search)


@pytest.mark.parametrize(
    "mode",
    [
        "success",
        "failed",
        "malformed",
        "cancel",
        "expired",
        "tamper_first",
        "tamper_result",
        "late_cancel",
        "late_expired",
        "late_claim",
        "audit_rollback",
        "final_audit_rollback",
    ],
)
def test_durable_correction_and_publication_fences(
    subject, accepted_vector_run, tmp_path, monkeypatch, mode
):
    client, _, root, app, engine, _ = subject
    app.state.research_store.files = ImmutableFileStore(tmp_path)
    calls = []
    errors = []
    originals = {}
    source_text = {}

    class HTTP:
        def request(self, base, path, secret, protocol, api_version, body, timeout, authorize):
            prompt = body["messages"][0]["content"]
            source, _ = json.JSONDecoder().raw_decode(prompt.split("Input: ", 1)[1])
            text = source["text"]
            correcting = "Repair ONLY location fields" in prompt
            if correcting:
                # An independent connection must see committed original before second dispatch.
                with engine.begin() as conn:
                    payload = conn.scalar(
                        sa.select(runs.c.payload).where(runs.c.id == accepted_vector_run[2])
                    )
                    audits = payload["graph_build_claim"]["correction_audits"]
                    assert any(
                        v["audit"]["first"]["proposal"] == originals[text]
                        and v["audit"]["correction"]["state"] == "dispatching"
                        for v in audits.values()
                    )
                    if mode in {"cancel", "expired"}:
                        if mode == "cancel":
                            payload["status"] = "cancelled"
                        else:
                            payload["lease_until"] = "2000-01-01T00:00:00+00:00"
                        conn.execute(
                            runs.update()
                            .where(runs.c.id == accepted_vector_run[2])
                            .values(payload=payload)
                        )
            with authorize():
                calls.append(correcting)
            label = "Alpha"
            assert text.count(label) == 2
            proposal = {
                "entities": [{"id": "e", "kind": "concept", "label": label}],
                "mentions": [{"id": "m", "entity_id": "e", "quote": label}],
                "claims": [],
            }
            originals[text] = copy.deepcopy(proposal)
            source_text[text] = True
            if correcting and mode != "failed":
                proposal["mentions"][0]["suffix"] = text[text.index(label) + len(label) :]
            if correcting and mode.startswith("late_"):
                with engine.begin() as conn:
                    payload = conn.scalar(
                        sa.select(runs.c.payload).where(runs.c.id == accepted_vector_run[2])
                    )
                    if mode == "late_cancel":
                        payload["status"] = "cancelled"
                    elif mode == "late_expired":
                        payload["lease_until"] = "2000-01-01T00:00:00+00:00"
                    else:
                        payload["graph_build_claim"]["id"] = "replacement-claim"
                    conn.execute(
                        runs.update()
                        .where(runs.c.id == accepted_vector_run[2])
                        .values(payload=payload)
                    )
            content = "not-json" if correcting and mode == "malformed" else json.dumps(proposal)
            return {"choices": [{"finish_reason": "stop", "message": {"content": content}}]}

    if mode in {"audit_rollback", "final_audit_rollback"}:
        import rpb.adapters.runs as run_module

        original_persist = run_module.persist

        class ThirdPartyError(RuntimeError):
            code = "f405"

        def fail_audit(conn, payload):
            original_persist(conn, payload)
            audits = payload.get("graph_build_claim", {}).get("correction_audits", {})
            boundary = "pending" if mode == "audit_rollback" else "completed"
            if any(a["audit"]["correction"]["state"] == boundary for a in audits.values()):
                raise ThirdPartyError("private diagnostic must not appear in public response")

        monkeypatch.setattr(run_module, "persist", fail_audit)

    if mode.startswith("tamper_"):
        import rpb.adapters.knowledge_graph_builder as builder

        original_seal = builder.seal_graph_view

        def corrupt(conn, project, view, *args, **kwargs):
            row = (
                conn.execute(
                    sa.select(graph_extractions).where(graph_extractions.c.view_id == view)
                )
                .mappings()
                .first()
            )
            if mode == "tamper_first":
                report = copy.deepcopy(row["validation_report"])
                report["attempts"][0]["proposal"] = copy.deepcopy(report["attempts"][1]["proposal"])
                values = {"validation_report": report}
            else:
                values = {"result_digest": "0" * 64}
            conn.execute(
                graph_extractions.update()
                .where(graph_extractions.c.view_id == view)
                .values(**values)
            )
            return original_seal(conn, project, view, *args, **kwargs)

        monkeypatch.setattr(builder, "seal_graph_view", corrupt)

    class DiagnosticProvider(GraphExtractionProvider):
        def extract_with_report(self, *args, **kwargs):
            try:
                return super().extract_with_report(*args, **kwargs)
            except Exception as exc:
                errors.append((type(exc).__name__, str(exc)))
                raise

    assert FirstPublicationWorker(
        app.state.run_store, tmp_path, FakePort, DiagnosticProvider(HTTP())
    ).run_once()
    with engine.connect() as conn:
        payload = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == accepted_vector_run[2]))
        assert mode == "audit_rollback" or "correction_audits" in payload["graph_build_claim"], (
            errors,
            calls,
            list(source_text),
        )
        audits = payload["graph_build_claim"].get("correction_audits", {})
        assert (mode == "audit_rollback" and not audits) or (
            audits and all(a["audit"]["first"]["status"] == "failed" for a in audits.values())
        )
        if mode == "success":
            assert payload["status"] == "succeeded"
            version = conn.scalar(sa.select(heads.c.version_id))
            reports = conn.execute(sa.select(graph_extractions.c.validation_report)).scalars().all()
            assert reports and all(len(r["attempts"]) == 2 for r in reports)
            assert len(calls) == len(source_text) * 2
        else:
            assert payload["status"] != "succeeded"
            for table in (heads, versions, graph_views, graph_extractions):
                assert conn.scalar(sa.select(sa.func.count()).select_from(table)) == 0
            if mode in {
                "cancel",
                "expired",
                "late_cancel",
                "late_expired",
                "late_claim",
                "final_audit_rollback",
            }:
                assert calls == (
                    [False, True]
                    if mode.startswith("late_") or mode == "final_audit_rollback"
                    else [False]
                )
                assert all(
                    a["audit"]["correction"]["state"] == "dispatching" for a in audits.values()
                )
            elif mode == "audit_rollback":
                assert calls == [False]
            elif mode in {"failed", "malformed"}:
                assert calls == [False, True]
                assert all(a["audit"]["correction"]["state"] == "failed" for a in audits.values())
    public = client.get(root + "/construction-runs/" + str(accepted_vector_run[2]))
    assert public.status_code == 200
    assert "private diagnostic" not in public.text
    if mode.startswith("tamper_") or mode in {"audit_rollback", "final_audit_rollback"}:
        assert payload["error"] == "PROVIDER_RESPONSE_INVALID"
        assert '"code":"PROVIDER_FAILED"' in public.text
        assert '"category":"provider"' in public.text
    assert "correction_audits" not in public.text and "location-correction-v1" not in public.text
    if mode == "success":
        response = client.get(root + "/graph", params={"knowledge_version_id": str(version)})
        assert response.status_code == 200, response.text
        assert response.json()["data"]["quality"]["status"] == "complete"
