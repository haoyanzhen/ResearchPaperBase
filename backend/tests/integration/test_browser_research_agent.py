"""Controlled E flow through the built UI, loopback HTTP and isolated PostgreSQL."""

import json
import os
from pathlib import Path

import sqlalchemy as sa
from playwright.sync_api import expect
from test_browser_business import browser_app  # noqa: F401
from test_browser_runs import configured_browser
from test_incremental_vector_view import EmptyGraph, published_baseline_and_second_run
from test_ingestion_preview import FakePort, accepted_vector_run
from test_research_agent_core import FREE_TARIFF, AgentHTTP, worker

from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.knowledge_tables import heads
from rpb.adapters.research_turn_tables import turns


def test_browser_research_agent_reconnect_and_open_bound_citation(monkeypatch, request, tmp_path):
    monkeypatch.setenv("RPB_RESEARCH_STRATEGY", "E")
    monkeypatch.setenv("RPB_RESEARCH_TARIFF", json.dumps(FREE_TARIFF))
    monkeypatch.delenv("RPB_RESEARCH_AGENT_DISABLED", raising=False)
    page, _, app, client, headers, root = configured_browser(monkeypatch, request)
    engine = request.getfixturevalue("browser_app")[2]
    subject = (client, headers, root, app, engine, None)
    accepted = accepted_vector_run.__wrapped__(subject)
    app.state.research_store.files = ImmutableFileStore(tmp_path)
    base, _, _ = published_baseline_and_second_run(subject, accepted, tmp_path, EmptyGraph())
    page.reload()
    page.wait_for_load_state("networkidle")
    region = page.get_by_role("region", name="研究会话", exact=True)
    region.get_by_label("研究会话标题").fill("原文与版本核验")
    region.get_by_role("button", name="创建研究会话", exact=True).click()
    conversation = region.get_by_role("region", name="研究对话", exact=True)
    conversation.get_by_label("研究问题", exact=True).fill("这篇论文报告了什么？")
    conversation.get_by_role("button", name="发送问题", exact=True).click()
    expect(conversation.get_by_text("等待执行…", exact=True)).to_be_visible()

    def reconnect_during_decision():
        if len(http.sent) != 1:
            return
        page.reload()
        expect(conversation.get_by_text("正在研究…", exact=True)).to_be_visible(timeout=10000)
        expect(conversation.get_by_text("分析问题与证据缺口", exact=True)).to_be_visible()
        expect(conversation.get_by_role("button", name="查看引用 [1]", exact=True)).to_have_count(0)

        assert FirstPublicationWorker(
            app.state.run_store, tmp_path, FakePort, EmptyGraph()
        ).run_once()
        expect(region.get_by_text("检测到知识库版本更新", exact=True)).to_be_visible(timeout=10000)
        expect(conversation.get_by_text("正在研究…", exact=True)).to_be_visible()
        if folder := os.getenv("AGENT_BROWSER_EVIDENCE"):
            page.screenshot(path=str(Path(folder) / "progress.png"), full_page=True)

    http = AgentHTTP(search=True, after=reconnect_during_decision)
    runner = worker(subject, tmp_path, http)
    assert runner.run_once()
    with engine.connect() as conn:
        row = conn.execute(sa.select(turns)).mappings().one()
        latest = conn.scalar(sa.select(heads.c.version_id))
    assert latest and latest != base and row["knowledge_version_id"] == base
    assert row["status"] == "succeeded" and row["payload"]["research_strategy"] == "E"
    assert row["payload"]["retrieval_trace"]["agent_summary"]["steps"] == 2
    assert len(http.sent) == 5
    reply = conversation.get_by_role("region", name="研究回复", exact=True)
    expect(reply).to_contain_text(http.answer + " [1]", timeout=10000)
    expect(region.get_by_text("检测到知识库版本更新", exact=True)).to_be_visible(timeout=10000)
    page.reload()
    expect(reply).to_contain_text(http.answer + " [1]", timeout=10000)
    expect(conversation.get_by_role("article", name="研究轮次")).to_have_count(1)
    expect(region).to_contain_text(f"当前知识版本：{latest}")
    expect(conversation).to_contain_text(f"本轮证据版本：{base}")
    expect(reply).to_contain_text("同版补查 1 次")
    expect(reply).to_contain_text("1 个子问题 · 0 项证据不足")
    expect(conversation).not_to_contain_text("alternate query")
    reply.get_by_role("button", name="查看引用 [1]", exact=True).click()
    citation = conversation.get_by_role("complementary", name="引用定位")
    expect(citation).to_contain_text(str(base))
    expect(citation).to_contain_text("定位已核验")
    expect(citation.locator("blockquote")).to_have_text(http.answer)
    expect(citation).not_to_contain_text("正在读取…")
    assert not runner.run_once() and len(http.sent) == 5
    if folder := os.getenv("AGENT_BROWSER_EVIDENCE"):
        page.screenshot(path=str(Path(folder) / "citation.png"), full_page=True)
    page.close()


def test_browser_research_constraint(monkeypatch, request, tmp_path):
    monkeypatch.setenv("RPB_RESEARCH_STRATEGY", "E")
    monkeypatch.setenv("RPB_RESEARCH_DELIVERY", "advisory")
    monkeypatch.setenv("RPB_RESEARCH_TARIFF", json.dumps(FREE_TARIFF))
    page, _, app, client, headers, root = configured_browser(monkeypatch, request)
    engine = request.getfixturevalue("browser_app")[2]
    subject = (client, headers, root, app, engine, None)
    accepted = accepted_vector_run.__wrapped__(subject)
    app.state.research_store.files = ImmutableFileStore(tmp_path)
    published_baseline_and_second_run(subject, accepted, tmp_path, EmptyGraph())
    page.reload()
    page.wait_for_load_state("networkidle")
    region = page.get_by_role("region", name="研究会话", exact=True)
    region.get_by_label("研究会话标题").fill("约束测试")
    region.get_by_role("button", name="创建研究会话", exact=True).click()
    chat = region.get_by_role("region", name="研究对话", exact=True)
    control = chat.get_by_label("Agent 约束", exact=True)
    expect(control).to_have_value("free")
    expect(control.locator("option")).to_have_text(["自由", "严格"])
    page.set_viewport_size({"width": 390, "height": 844})
    chat.get_by_role("button", name="了解 Agent 约束").click()
    dialog = page.get_by_role("dialog", name="Agent 约束说明")
    expect(dialog).to_contain_text("deepseek-flash-1214")
    expect(dialog.locator(".metric-row")).to_have_count(4)
    expect(dialog.locator(".metric-row").first).to_contain_text("多 5 题")
    dialog.get_by_role("button", name="引用错误").click()
    expect(dialog.locator(".metric-row").last).to_contain_text("少 3 题")
    dialog.get_by_role("button", name="中位耗时").click()
    expect(dialog.locator(".metric-row").last).to_contain_text("多 19.0 秒")
    dialog.locator("summary").click()
    expect(dialog.locator("tbody tr")).to_have_count(4)
    expect(dialog.locator("tbody tr").last.locator("th")).to_contain_text("推荐严格")
    expect(dialog.locator("tbody tr").last.locator("td")).to_have_text(
        ["6 → 6", "19 → 17", "17 → 14"]
    )
    expect(dialog).to_contain_text("自由 → 严格")
    assert dialog.evaluate("e=>e.scrollWidth<=e.clientWidth")
    page.keyboard.press("Escape")
    expect(dialog).not_to_be_visible()
    page.set_viewport_size({"width": 1366, "height": 920})

    class Controlled(AgentHTTP):
        def request(self, base, path, secret, protocol, version, body, timeout, authorize):
            system = body["messages"][0]["content"]
            if system.startswith("Plan"):
                return super().request(
                    base, path, secret, protocol, version, body, timeout, authorize
                )
            with authorize():
                self.sent.append(body["messages"])
            assert system.startswith(("Write", "Review"))
            text = '{"issues":[]}' if system.startswith("Review") else "Answer. [s1:1]"
            return {"choices": [{"message": {"content": text}, "finish_reason": "stop"}]}

    for level, label, expected in [
        ("free", "自由", ["Write"]),
        ("strict", "严格", ["Plan", "Plan", "Write", "Review"]),
    ]:
        if level != "free":
            control.select_option(level)
        chat.get_by_label("研究问题", exact=True).fill("对比这篇论文的结果 " + label)
        with page.expect_response(
            lambda r: r.url.endswith("/messages") and r.request.method == "POST"
        ) as sent:
            chat.get_by_role("button", name="发送问题", exact=True).click()
        assert sent.value.status == 202
        assert sent.value.request.post_data_json["agent_constraint"] == level
        expect(control).to_be_disabled()
        http = Controlled(search=True)
        monkeypatch.delenv("RPB_RESEARCH_DELIVERY")
        assert worker(subject, tmp_path, http).run_once()
        monkeypatch.setenv("RPB_RESEARCH_DELIVERY", "advisory")
        assert [m[0]["content"].split()[0] for m in http.sent] == expected
        expect(chat.get_by_role("button", name="查看引用 [1]", exact=True).last).to_be_visible()
        expect(control).to_be_enabled()
        if level != "strict":
            question = chat.get_by_role("article", name="研究轮次").last
            question.get_by_text("历史问题资料分类：尚未确认", exact=True).click()
            question.get_by_label("问题分类", exact=True).select_option("public")
            question.get_by_label("分类依据", exact=True).fill("公开合成问题")
            question.get_by_role("button", name="确认问题分类", exact=True).click()
            expect(question.get_by_text("历史问题资料分类：已确认公开", exact=True)).to_be_visible()
        page.reload()
        expect(chat.get_by_text("Agent 约束 · " + label, exact=True)).to_be_visible()
        expect(control).to_have_value("free")
    expect(chat.get_by_role("button", name="查看引用 [1]", exact=True)).to_have_count(2)
    page.close()
