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
