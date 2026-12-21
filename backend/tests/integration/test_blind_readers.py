"""Opt-in Chromium acceptance against the existing 27B tunnel and isolated storage."""

import json
import os
import re
import time
from pathlib import Path
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from playwright.sync_api import expect
from test_browser_business import browser_app as browser_app
from test_browser_runs import configured_browser
from test_incremental_vector_view import EmptyGraph
from test_ingestion_preview import embedding_factory
from test_material_analysis import setup_txt, view
from test_mixed_publication_failure import accept_material
from test_paper_screening import classify
from test_search_terms import post

from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.llm_worker import LLMWorker
from rpb.adapters.research_agent import ResearchAgent
from rpb.adapters.research_local import (
    BASE,
    FREE_TARIFF,
    MODEL,
    LocalHTTP,
    LocalResearchProvider,
    enable_local_research,
)
from rpb.adapters.research_turn_tables import turns
from rpb.adapters.research_worker import ResearchWorker

FIXTURES = Path(__file__).with_name("blind_readers")


def test_blind_readers(monkeypatch, request, tmp_path):
    run_readers(
        monkeypatch,
        request,
        tmp_path,
        "LANTERN",
        FIXTURES,
        ("bench", "sky"),
        os.getenv("BLIND_27B_EVIDENCE"),
    )


def test_transfer_readers(monkeypatch, request, tmp_path):
    run_readers(
        monkeypatch,
        request,
        tmp_path,
        "AURELIA",
        FIXTURES.with_name("transfer_readers"),
        ("scale", "phase", "recovery"),
        os.getenv("TRANSFER_27B_EVIDENCE"),
    )


def test_dialog_readers(monkeypatch, request, tmp_path):
    run_readers(
        monkeypatch,
        request,
        tmp_path,
        "VELORA",
        FIXTURES.with_name("dialog_readers"),
        ("fringe", "null", "archive"),
        os.getenv("DIALOG_27B_EVIDENCE"),
    )


def test_peer_readers(monkeypatch, request, tmp_path):
    run_readers(
        monkeypatch,
        request,
        tmp_path,
        "MIRREN",
        FIXTURES.with_name("peer_readers"),
        ("line", "filter", "check"),
        os.getenv("PEER_27B_EVIDENCE"),
    )


@pytest.mark.parametrize(
    ("series", "folder", "keys", "indices"),
    [
        ("LANTERN", "blind_readers", ("bench", "sky"), (8,)),
        ("AURELIA", "transfer_readers", ("scale", "phase", "recovery"), (1, 4)),
        ("VELORA", "dialog_readers", ("fringe", "null", "archive"), (1, 3, 5, 7)),
        ("MIRREN", "peer_readers", ("line", "filter", "check"), (1,)),
    ],
)
def test_peer_operator_regression(monkeypatch, request, tmp_path, series, folder, keys, indices):
    location = os.getenv("PEER_OPERATOR_27B_EVIDENCE")
    run_readers(
        monkeypatch,
        request,
        tmp_path,
        series,
        FIXTURES.with_name(folder),
        keys,
        str(Path(location) / series) if location else None,
        indices=indices,
    )


@pytest.mark.parametrize(
    ("series", "folder", "keys", "number"),
    [
        ("LANTERN", "blind_readers", ("bench", "sky"), 1),
        ("AURELIA", "transfer_readers", ("scale", "phase", "recovery"), 3),
    ],
)
def test_advisory_followup_examples(monkeypatch, request, tmp_path, series, folder, keys, number):
    directory = os.getenv("VALUE_FOLLOWUP_27B_EVIDENCE")
    monkeypatch.setenv("BLIND_ADVISORY", "1")
    run_readers(
        monkeypatch,
        request,
        tmp_path,
        series,
        FIXTURES.with_name(folder),
        keys,
        str(Path(directory) / series) if directory else None,
        example=number,
    )


def run_readers(
    monkeypatch, request, tmp_path, series, fixtures, keys, location, *, indices=None, example=None
):
    if not location:
        pytest.skip("Requires explicit consent for synthetic data on local Qwen")
    output = Path(location)
    output.mkdir(parents=True, exist_ok=False)
    monkeypatch.setenv("RPB_EMBEDDING_PYTHON", os.environ["E5_TEST_PYTHON"])
    monkeypatch.setenv("RPB_EMBEDDING_MODEL_DIR", os.environ["E5_TEST_MODEL_DIR"])
    monkeypatch.setenv("RPB_RESEARCH_STRATEGY", "E")
    monkeypatch.setenv("RPB_RESEARCH_TARIFF", json.dumps(FREE_TARIFF))
    advisory = os.getenv("BLIND_ADVISORY") == "1"
    if advisory:
        monkeypatch.setenv("RPB_RESEARCH_DELIVERY", "advisory")
    enable_local_research()
    model = MODEL
    page, _, app, c, h, root = configured_browser(monkeypatch, request)
    engine = request.getfixturevalue("browser_app")[2]
    budget = int(os.getenv("BLIND_OUTPUT_LIMIT", "1024"))
    assert budget in (1024, 4096)
    completions = []

    # Only the opt-in synthetic fixtures can install this observer. Never record
    # the request, credentials, raw provider envelope or reasoning fields.
    events = []
    original_call = ResearchAgent.call
    original_render = ResearchAgent.render

    def observed_call(agent, system, stage, task, sources, authorize, record):
        event = {"stage": stage, "scope": task.get("scope"), "source_count": len(sources)}
        events.append(event)
        for key in (
            "discussion",
            "contested",
            "narrowed",
            "line_id",
            "program_proofs",
            "verified_calculation",
        ):
            if key in task:
                event[key] = task[key]
        if "count_checks" in task:
            event["count_checks"] = task["count_checks"]
        if stage == "agent_review":
            if "checked_counts" in task:
                event["checked_counts"] = task["checked_counts"]
            event["subject"] = task.get("claim", task.get("draft"))
            event["passages"] = [s.get("excerpt", s.get("sentences")) for s in sources]
        if stage == "agent_revision":
            event["feedback"] = task["issues"]
        raw = original_call(agent, system, stage, task, sources, authorize, record)
        if agent.advisory and stage == "agent_synthesis":
            event["candidate"] = raw
            event["seconds"] = round(time.monotonic() - started, 3)
            return raw
        try:
            obj = json.loads(raw)
            fields = ("questions", "action", "claims", "additions", "issues", "reply", "edits")
            event["output"] = {k: obj[k] for k in fields if isinstance(obj, dict) and k in obj}
        except ValueError, TypeError:
            event["error"] = "invalid_json"
        return raw

    def observed_render(agent, claims, visible, **kwargs):
        event = {"stage": "controller_render", "claims": claims}
        events.append(event)
        draft, groups, proofs = original_render(agent, claims, visible, **kwargs)
        event.update(draft=draft, proofs=proofs, repair=kwargs.get("missing_sources"))
        return draft, groups, proofs

    def instrument(method):
        def wrapped(agent, *args, **kwargs):
            try:
                return method(agent, *args, **kwargs)
            except Exception as exc:
                import traceback

                sites = [
                    [f.name, f.lineno, f.line]
                    for f in traceback.extract_tb(exc.__traceback__)
                    if "research" in f.filename or f.filename.endswith("/agent.py")
                ]
                events.append(
                    {"stage": method.__name__, "error": type(exc).__name__, "sites": sites}
                )
                raise

        return wrapped

    monkeypatch.setattr(ResearchAgent, "call", instrument(observed_call))
    monkeypatch.setattr(ResearchAgent, "render", instrument(observed_render))
    for name in ("generate", "plan"):
        monkeypatch.setattr(ResearchAgent, name, instrument(getattr(ResearchAgent, name)))

    class ObservedHTTP(LocalHTTP):
        def request(self, base_url, path, *args, **kwargs):
            response = super().request(base_url, path, *args, **kwargs)
            if path == "/chat/completions":
                choice = response["choices"][0]
                item = {
                    "finish": choice["finish_reason"],
                    "tokens": response["usage"]["completion_tokens"],
                }
                try:
                    obj = json.loads(choice["message"]["content"])
                    if isinstance(obj, dict):
                        item["kind"] = next(
                            (k for k in ("questions", "claims", "issues", "additions") if k in obj),
                            "other",
                        )
                        if isinstance(obj.get("issues"), list):
                            item["issue_count"] = len(obj["issues"])
                except ValueError, TypeError:
                    item["kind"] = "invalid_json"
                completions.append(item)
            return response

    http = ObservedHTTP()
    response = post(
        c,
        h,
        "/api/v1/me/llm-configs",
        {
            "name": "27B version acceptance",
            "provider": "custom",
            "protocol": "openai_chat",
            "base_url": BASE + "/v1",
            "secret": {"operation": "set", "value": "local-eval-no-auth"},
            "parameters": {
                "temperature": 0,
                "max_output_tokens": budget,
                "custom_params": {"reasoning_effort": "none"},
            },
            "timeout_seconds": 90,
            "model_context_windows": {model: 262144},
        },
        str(uuid4()),
    )
    assert response.status_code == 201, response.text
    config_id = response.json()["data"]["id"]
    response = post(
        c, h, f"/api/v1/me/llm-configs/{config_id}/test", {"model_id": model}, str(uuid4())
    )
    assert response.status_code == 202, response.text
    assert LLMWorker(app.state.term_store.llm, http).run_once()
    selection = {"source": "user", "config_id": config_id, "model_id": model}
    response = c.put(
        "/api/v1/me/model-selection",
        headers=h,
        json={
            "selection": selection,
            "expected_revision": view(c, "/api/v1/me/model-selection")["revision"],
        },
    )
    assert response.status_code == 200, response.text

    embeddings = embedding_factory()
    publisher = FirstPublicationWorker(app.state.run_store, tmp_path, embeddings, EmptyGraph())
    app.state.research_store.files = ImmutableFileStore(tmp_path)
    worker = ResearchWorker(
        app.state.research_store,
        tmp_path,
        embeddings,
        LocalResearchProvider(http),
    )

    cw = root + "/construction-workspace"
    classify(c, h, root, view(c, cw)["topic_source"]["source_id"])
    for key in keys:
        url, _, _ = setup_txt(
            c,
            h,
            root,
            app.state.run_store,
            engine,
            selection,
            text=(fixtures / f"{key}.txt").read_text(),
            title=f"{series} {key}",
            classify_topic=False,
        )
        accept_material(c, h, url)
        assert publisher.run_once()
        assert view(c, url)["status"] == "succeeded"
    version = view(c, root)["default_knowledge_version_id"]
    assets = {a["id"]: a["title"].split()[-1] for a in view(c, root + "/materials")["items"]}
    assert set(assets.values()) == set(keys)
    data = json.loads((fixtures / "questions.json").read_text())
    cases = [(item[0], item[1]) for item in data]
    assert len({item[1] for item in cases}) == len(cases) == (4 if series == "MIRREN" else 9)
    selected = list(enumerate(cases, 1))
    if example is not None:
        assert advisory and indices is None
        selected = [selected[example - 1]]
    if indices is not None:
        from rpb.adapters.research_agent_prompts import computation_guidance

        selected = [(idx, row) for idx, row in selected if computation_guidance(row[1])]
        assert tuple(idx for idx, _ in selected) == indices
    sessions = set()
    failures = []
    page.reload()
    region = page.get_by_role("region", name="研究会话", exact=True)
    for idx, (role, question) in selected:
        region.get_by_label("研究会话标题").fill(f"{role} {idx}")
        with page.expect_response(
            lambda r: r.url.endswith("/research-sessions") and r.request.method == "POST"
        ) as created:
            region.get_by_role("button", name="创建研究会话", exact=True).click()
        assert created.value.status == 201
        session = created.value.json()["data"]["id"]
        assert session not in sessions
        sessions.add(session)
        session_url = root + "/research-sessions/" + session
        expect(region.get_by_role("heading", name=f"{role} {idx}", exact=True)).to_be_visible()
        conversation = region.get_by_role("region", name="研究对话", exact=True)
        model_select = conversation.get_by_label("本轮模型")
        option = model_select.locator("option").filter(has_text="27B version acceptance")
        expect(option).to_have_count(1)
        model_select.select_option(value=option.get_attribute("value"))
        if advisory:
            conversation.get_by_label("Agent 约束", exact=True).select_option("strict")
        conversation.get_by_label("研究问题", exact=True).fill(question)
        with page.expect_response(
            lambda r: r.url.endswith("/messages") and r.request.method == "POST"
        ) as sent:
            conversation.get_by_role("button", name="发送问题", exact=True).click()
        assert sent.value.status == 202, sent.value.text()
        admitted = sent.value.json()["data"]
        if advisory:
            with engine.connect() as conn:
                queued = conn.scalar(
                    sa.select(turns.c.payload).where(
                        turns.c.attempt_id == UUID(admitted["attempt_id"])
                    )
                )
            assert queued["research_strategy"] == "E" and queued["agent_tariff"] == FREE_TARIFF
            assert queued["delivery_mode"] == "advisory"
        started = time.monotonic()
        events.clear()
        completions.clear()
        assert worker.run_once()
        result = view(c, session_url + "/attempts/" + admitted["attempt_id"])
        assert result["task"]["knowledge_version_id"] == version
        with engine.connect() as conn:
            payload = conn.scalar(
                sa.select(turns.c.payload).where(turns.c.attempt_id == UUID(admitted["attempt_id"]))
            )
        assert payload["research_strategy"] == "E" and payload["agent_tariff"] == FREE_TARIFF
        if advisory:
            assert payload.get("delivery_mode") == "advisory"
            assert len(completions) <= 6
        calls = payload["agent_calls"]
        count = sum(call["kind"] == "generation" for call in calls)
        assert count <= 22 and all(call["fee_bound"] == 0 for call in calls)
        answer = result["accepted_text"]
        record = dict(
            question=question,
            role=role,
            status=result["status"],
            answer=answer,
            version=version,
            session=session,
            report=result.get("research_report"),
            calls=count,
            completions=completions,
            diagnostics=events,
            delivery=payload.get("retrieval_trace", {}).get("delivery_summary"),
            output_limit=budget,
            seconds=round(time.monotonic() - started, 3),
            refs=[],
            error=result.get("error"),
        )
        path = output / f"{idx}.json"
        path.write_text(json.dumps(record, ensure_ascii=False, indent=2))
        print(idx, result["status"], count, flush=True)
        if result["status"] != "succeeded":
            assert not answer and result["status"] == "failed"
            page.reload()
            failed = region.get_by_role("article", name="研究轮次")
            expect(failed).to_contain_text("生成失败")
            expect(failed).to_contain_text(question)
            failed.screenshot(path=str(output / f"{idx}.png"))
            failures.append(idx)
            continue
        assert all(call["status"] == "settled" for call in calls)
        assert record["report"]["searches"] <= 2 and answer
        page.reload()
        rows = region.get_by_role("article", name="研究轮次")
        expect(rows).to_have_count(1)
        expect(rows).to_contain_text(question)
        expect(rows).to_contain_text(answer)
        refs = result["evidence"]
        assert {int(n) for n in re.findall(r"\[(\d+)\]", answer)} == set(range(1, len(refs) + 1))
        for number, ref in enumerate(refs, 1):
            assert ref["knowledge_version_id"] == version
            with page.expect_response(
                lambda r: "/evidence/" in r.url and r.request.method == "GET"
            ) as hit:
                rows.get_by_role("button", name=f"查看引用 [{number}]", exact=True).first.click()
            assert hit.value.status == 200
            evidence = hit.value.json()["data"]
            assert evidence["id"] == ref["id"] and evidence["knowledge_version_id"] == version
            assert evidence["resolution"]["integrity"] == "verified"
            key = assets[evidence["asset_id"]]
            doc = (fixtures / f"{key}.txt").read_text()
            loc = evidence["locator"]
            assert 0 <= loc["start_offset"] < loc["end_offset"] <= len(doc)
            assert evidence["excerpt"] == doc[loc["start_offset"] : loc["end_offset"]]
            sidebar = page.get_by_role("complementary", name="引用定位")
            expect(sidebar.locator("blockquote")).to_have_text(evidence["excerpt"])
            sidebar.get_by_role("button", name="关闭引用").click()
            record["refs"].append(dict(source=key, **evidence))
            path.write_text(json.dumps(record, ensure_ascii=False, indent=2))
        rows.screenshot(path=str(output / f"{idx}.png"))
    assert not failures, failures
