"""Opt-in Chromium acceptance against the existing 27B tunnel and isolated storage."""

import json
import os
from pathlib import Path
from time import time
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
from test_pdf_material import material_pdf_file
from test_search_terms import post

from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.llm_worker import LLMWorker
from rpb.adapters.research_turn_tables import turns
from rpb.adapters.research_worker import ResearchWorker


def test_live_27b_research_cross_version(monkeypatch, request, tmp_path):
    output_dir = os.environ.get("KNOWLEDGE_27B_EVIDENCE")
    if output_dir is None:
        pytest.skip("requires explicit approval to run against the 27B test tunnel")
    assert os.environ.get("E5_TEST_MODEL_DIR") and os.environ.get("E5_TEST_PYTHON")
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=False)
    repo = Path(__file__).resolve().parents[3]
    monkeypatch.syspath_prepend(str(repo / "evaluations/research_rag_v1"))
    import real_runtime
    from vllm_capacity import EvaluatedResearchProvider

    monkeypatch.setattr(real_runtime, "START", time() - 1)
    monkeypatch.setattr(real_runtime, "DEADLINE", time() + 600)
    monkeypatch.setattr(real_runtime, "OUT", output)
    local = os.getenv("LOCAL_RESEARCH_E") == "1"
    if local:
        from rpb.adapters.research_local import (
            FREE_TARIFF,
            LocalHTTP,
            LocalResearchProvider,
            enable_local_research,
        )

        monkeypatch.setenv("RPB_EMBEDDING_PYTHON", os.environ["E5_TEST_PYTHON"])
        monkeypatch.setenv("RPB_EMBEDDING_MODEL_DIR", os.environ["E5_TEST_MODEL_DIR"])
        monkeypatch.setenv("RPB_RESEARCH_STRATEGY", "E")
        monkeypatch.setenv("RPB_RESEARCH_TARIFF", json.dumps(FREE_TARIFF))
        enable_local_research()
    model = real_runtime.MODEL
    page, _, app, c, h, root = configured_browser(monkeypatch, request)
    engine = request.getfixturevalue("browser_app")[2]

    class PublishAfterReply(LocalHTTP if local else real_runtime.BudgetHTTP):
        after_reply = None

        def request(self, base_url, path, *args, **kwargs):
            result = super().request(base_url, path, *args, **kwargs)
            if local and path == "/chat/completions":
                with (output / "model.jsonl").open("a") as stream:
                    stream.write(
                        json.dumps(result["choices"][0]["message"]["content"], ensure_ascii=False)
                        + "\n"
                    )
            if self.after_reply is not None and path == "/chat/completions":
                publish = self.after_reply
                self.after_reply = None
                publish()
            return result

    http = PublishAfterReply()
    response = post(
        c,
        h,
        "/api/v1/me/llm-configs",
        {
            "name": "27B version acceptance",
            "provider": "custom",
            "protocol": "openai_chat",
            "base_url": real_runtime.BASE + "/v1",
            "secret": {"operation": "set", "value": "local-eval-no-auth"},
            "parameters": {
                "temperature": 0,
                "max_output_tokens": 1024,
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
        LocalResearchProvider(http) if local else EvaluatedResearchProvider(http),
    )

    cw = root + "/construction-workspace"
    classify(c, h, root, view(c, cw)["topic_source"]["source_id"])
    first_text = "The synthetic instrument ALDER has a recorded calibration of 24 millivolts."
    second_text = "The synthetic instrument BIRCH has a recorded calibration of 61 millivolts."
    if local:
        first_text += "\nGroup A measured a KX9 efficiency of 72 percent."
        second_raw = material_pdf_file(
            second_text, "Group B measured a KX9 efficiency of 61 percent."
        )
    else:
        second_raw = material_pdf_file(second_text)
    first_url, _, _ = setup_txt(
        c, h, root, app.state.run_store, engine, selection, text=first_text, classify_topic=False
    )
    accept_material(c, h, first_url)
    assert publisher.run_once()
    v1 = view(c, root)["default_knowledge_version_id"]
    (first_asset,) = view(c, root + "/materials")["items"]

    second_url, _, _ = setup_txt(
        c,
        h,
        root,
        app.state.run_store,
        engine,
        selection,
        extension="pdf",
        raw=second_raw,
        classify_topic=False,
    )
    accept_material(c, h, second_url)
    assert view(c, root)["default_knowledge_version_id"] == v1

    page.reload()
    region = page.get_by_role("region", name="研究会话", exact=True)
    region.get_by_label("研究会话标题").fill("27B 知识版本切换验收")
    with page.expect_response(
        lambda r: r.url.endswith("/research-sessions") and r.request.method == "POST"
    ) as created:
        region.get_by_role("button", name="创建研究会话", exact=True).click()
    assert created.value.status == 201
    session = created.value.json()["data"]["id"]
    session_url = root + "/research-sessions/" + session

    def turn(question):
        conversation = region.get_by_role("region", name="研究对话", exact=True)
        model_select = conversation.get_by_label("本轮模型")
        option = model_select.locator("option").filter(has_text="27B version acceptance")
        expect(option).to_have_count(1)
        model_select.select_option(value=option.get_attribute("value"))
        conversation.get_by_label("研究问题", exact=True).fill(question)
        with page.expect_response(
            lambda r: r.url.endswith("/messages") and r.request.method == "POST"
        ) as sent:
            conversation.get_by_role("button", name="发送问题", exact=True).click()
        assert sent.value.status == 202, sent.value.text()
        admitted = sent.value.json()["data"]
        assert worker.run_once()
        result = view(c, session_url + "/attempts/" + admitted["attempt_id"])
        assert result["status"] == "succeeded", result
        if local:
            assert result["research_report"]["questions"] >= 1
            with engine.connect() as conn:
                payload = conn.scalar(
                    sa.select(turns.c.payload).where(
                        turns.c.attempt_id == UUID(admitted["attempt_id"])
                    )
                )
            assert payload["research_strategy"] == "E" and payload["agent_tariff"] == FREE_TARIFF
            calls = payload["agent_calls"]
            assert all(call["status"] == "settled" and call["fee_bound"] == 0 for call in calls)
            assert 1 <= sum(c["kind"] == "generation" for c in calls) <= 22
            with (output / "turns.jsonl").open("a") as stream:
                stream.write(
                    json.dumps(
                        {
                            "question": question,
                            "answer": result["accepted_text"],
                            "report": result["research_report"],
                            "version": result["task"]["knowledge_version_id"],
                            "calls": [
                                {
                                    k: c.get(k)
                                    for k in (
                                        "kind",
                                        "input_tokens",
                                        "output_reserve",
                                        "completion_tokens",
                                        "status",
                                        "request_digest",
                                        "fee_bound",
                                    )
                                }
                                for c in calls
                            ],
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
        return admitted, result

    published = []

    def publish_during_first_reply():
        assert publisher.run_once()
        assert view(c, second_url)["status"] == "succeeded"
        published.append(view(c, root)["default_knowledge_version_id"])

    http.after_reply = publish_during_first_reply
    _, before = turn("What is the recorded calibration of ALDER in millivolts? Cite the source.")
    (v2,) = published
    assert v2 != v1
    assert before["task"]["knowledge_version_id"] == v1
    expect(region.get_by_text("检测到知识库版本更新", exact=True)).to_be_visible(timeout=15000)
    conversation = region.get_by_role("region", name="研究对话", exact=True)
    conversation.get_by_text("历史问题资料分类：尚未确认", exact=True).click()
    conversation.get_by_label("问题分类", exact=True).select_option("public")
    conversation.get_by_label("分类依据", exact=True).fill("仅包含合成的仪器校准测试问题")
    conversation.get_by_role("button", name="确认问题分类", exact=True).click()
    expect(conversation.get_by_text("历史问题资料分类：已确认公开", exact=True)).to_be_visible()
    _, after = turn("What is the recorded calibration of BIRCH in millivolts? Cite the source.")
    assert after["task"]["knowledge_version_id"] == v2
    with engine.connect() as conn:
        actual = list(
            conn.scalars(sa.select(turns.c.knowledge_version_id).order_by(turns.c.created_at))
        )
    assert actual == [UUID(v1), UUID(v2)]
    (second_asset,) = [
        a for a in view(c, root + "/materials")["items"] if a["id"] != first_asset["id"]
    ]
    page.reload()
    rows = page.get_by_role("article", name="研究轮次")
    expect(rows).to_have_count(2)
    observations = []
    for index, (result, version, asset, expected) in enumerate(
        [(before, v1, first_asset, "24 millivolts"), (after, v2, second_asset, "61 millivolts")]
    ):
        assert expected in result["accepted_text"].lower(), result
        ref = next(r for r in result["evidence"] if r["asset_id"] == asset["id"])
        assert all(r["knowledge_version_id"] == version for r in result["evidence"])
        path = root + "/evidence/" + ref["id"]
        located = c.get(path, params={"knowledge_version_id": version})
        assert located.status_code == 200, located.text
        evidence = located.json()["data"]
        assert expected in evidence["excerpt"] and evidence["resolution"]["integrity"] == "verified"
        wrong = v2 if version == v1 else v1
        assert c.get(path, params={"knowledge_version_id": wrong}).status_code == 404
        reply = rows.nth(index).get_by_role("region", name="研究回复")
        expect(reply).to_contain_text(expected)
        with page.expect_response(
            lambda r: "/evidence/" in r.url and r.request.method == "GET"
        ) as opened:
            reply.get_by_role("button", name="查看引用 [1]", exact=True).first.click()
        assert opened.value.status == 200
        clicked = opened.value.json()["data"]
        assert clicked["id"] == ref["id"] and clicked["knowledge_version_id"] == version
        sidebar = page.get_by_role("complementary", name="引用定位")
        expect(sidebar).to_contain_text(expected)
        sidebar.get_by_role("button", name="读取原版文件").click()
        with page.expect_download() as downloaded:
            sidebar.get_by_role("link", name="下载已授权原版文件").click()
        assert downloaded.value.failure() is None
        original = b"\xef\xbb\xbf" + first_text.encode() if index == 0 else second_raw
        assert Path(downloaded.value.path()).read_bytes() == original
        sidebar.get_by_role("button", name="关闭引用").click()
        observations.append({"answer": result["accepted_text"], "reference": evidence})
    if local:

        def confirm_latest():
            pending = rows.last.get_by_text("历史问题资料分类：尚未确认", exact=True)
            pending.click()
            rows.last.get_by_label("问题分类", exact=True).select_option("public")
            rows.last.get_by_label("分类依据", exact=True).fill("公开合成测量问题")
            rows.last.get_by_role("button", name="确认问题分类", exact=True).click()
            confirmed = rows.last.get_by_text("历史问题资料分类：已确认公开", exact=True)
            expect(confirmed).to_be_visible()

        confirm_latest()
        _, comparison = turn("A组和B组对 KX9 的效率测量一致吗？分别给出数值。")
        answer = comparison["accepted_text"]
        assert "不一致" not in answer and "测量一致" not in answer
        assert all(token in answer for token in ("72", "61", "11 个百分点", "无法判断统计相容性"))
        assert {r["asset_id"] for r in comparison["evidence"]} == {
            first_asset["id"],
            second_asset["id"],
        }
        expect(rows).to_have_count(3)
        expect(rows.last).to_contain_text("11 个百分点")
        confirm_latest()
        _, gap = turn("KX9 效率测量的日期是什么？")
        assert gap["research_report"]["unresolved"] >= 1
        assert "本轮摘录不足以回答" in gap["accepted_text"]
        assert not gap["evidence"]
        page.reload()
        expect(rows).to_have_count(4)
        expect(rows.last).to_contain_text("本轮摘录不足以回答")
        for result in (comparison, gap):
            assert result["task"]["knowledge_version_id"] == v2
            observations.append(
                {
                    "answer": result["accepted_text"],
                    "report": result["research_report"],
                    "references": result["evidence"],
                }
            )
    (output / "observations.json").write_text(
        json.dumps(
            {"model": model, "session": session, "versions": [v1, v2], "turns": observations},
            ensure_ascii=False,
            indent=2,
        )
    )
    page.screenshot(path=str(output / "conversation.png"))
