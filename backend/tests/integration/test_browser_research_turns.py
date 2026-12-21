"""Research browser flow against real HTTP, isolated PG and controlled providers."""

import re
from pathlib import Path

import pytest
import sqlalchemy as sa
from playwright.sync_api import expect
from test_browser_business import browser_app  # noqa: F401
from test_browser_runs import configured_browser
from test_incremental_graph_view import Extractor
from test_incremental_vector_view import published_baseline_and_second_run
from test_ingestion_preview import FakePort, accepted_vector_run
from test_research_worker import QueryPort, Reply

from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.knowledge_tables import heads
from rpb.adapters.research_turn_tables import turns
from rpb.adapters.research_worker import ResearchWorker


def test_research_browser_turn_history_stream_restore_and_original_evidence(
    monkeypatch, request, tmp_path
):
    page, _, app, client, headers, root = configured_browser(monkeypatch, request)
    subject = (client, headers, root, app, request.getfixturevalue("browser_app")[2], None)
    accepted = accepted_vector_run.__wrapped__(subject)
    app.state.research_store.files = ImmutableFileStore(tmp_path)
    v1, _, _ = published_baseline_and_second_run(subject, accepted, tmp_path, Extractor())
    page.reload()
    region = page.get_by_role("region", name="研究会话", exact=True)
    region.get_by_label("研究会话标题").fill("研究问答闭环")
    region.get_by_role("button", name="创建研究会话", exact=True).click()
    conversation = region.get_by_role("region", name="研究对话", exact=True)
    question = conversation.get_by_label("研究问题", exact=True)
    question.fill("第一轮问题😀")
    conversation.get_by_role("button", name="发送问题", exact=True).click()
    expect(conversation.get_by_text("等待执行…", exact=True)).to_be_visible()

    def publish_during_reply():
        assert FirstPublicationWorker(
            app.state.run_store, tmp_path, FakePort, Extractor()
        ).run_once()

    reply = Reply(text="已核验的受控回复😀", after=publish_during_reply)
    worker = ResearchWorker(app.state.research_store, tmp_path, QueryPort, reply)
    assert worker.run_once()
    expect(conversation.get_by_text(reply.text, exact=True)).to_be_visible(timeout=10000)
    expect(region.get_by_text("检测到知识库版本更新", exact=True)).to_be_visible(timeout=10000)
    with subject[4].connect() as conn:
        v2 = conn.scalar(sa.select(heads.c.version_id))
    assert v2 is not None and v2 != v1
    panel = conversation.get_by_role("complementary", name="本轮依据")
    expect(panel).to_contain_text(str(v1))
    expect(panel).to_contain_text("历史版本")
    expect(panel).to_contain_text("向量检索")
    expect(panel).to_contain_text("摘要")
    reply.after = None
    conversation.get_by_role("button", name="证据 1（摘要）", exact=True).click()
    expect(conversation.get_by_role("complementary", name="引用定位")).to_contain_text("定位已核验")
    expect(conversation.get_by_role("complementary", name="引用定位")).not_to_contain_text(
        "正在读取…"
    )
    conversation.get_by_role("button", name="查看原版图谱", exact=True).click()
    graph = conversation.get_by_role("region", name="原版本图谱", exact=True)
    expect(graph).to_contain_text(str(v1))
    expect(graph.get_by_role("button", name="关系依据 1").first).to_be_visible()
    graph.get_by_role("button", name="关系依据 1").first.click()
    expect(conversation.get_by_role("complementary", name="引用定位")).to_contain_text(str(v1))
    conversation.get_by_role("button", name="查看原版图谱", exact=True).click()
    expect(graph.get_by_role("button", name="关系依据 1").first).to_be_visible()
    nodes = graph.locator("button").filter(has_text="（")
    changed = False
    for node_button in nodes.all():
        if node_button.is_enabled():
            label = node_button.inner_text()
            node_button.click()
            expect(graph.get_by_role("button", name=label, exact=True)).to_be_disabled()
            expect(graph).to_contain_text(str(v1))
            changed = True
            break
    assert changed, "Fixture must exercise a different graph node"

    question.fill("追问草稿")
    conversation.get_by_role("button", name="发送问题", exact=True).click()
    expect(conversation.get_by_label("问题分类", exact=True)).to_be_focused()
    expect(conversation.get_by_role("article", name="研究轮次")).to_have_count(1)
    conversation.get_by_text("历史问题资料分类：尚未确认", exact=True).click()
    conversation.get_by_role("button", name="去确认第 1 轮").click()
    expect(question).to_have_value("追问草稿")
    conversation.get_by_label("问题分类", exact=True).select_option("public")
    conversation.get_by_label("分类依据", exact=True).fill("公开研究问题，不含私人内容")
    conversation.get_by_role("button", name="确认问题分类", exact=True).click()
    expect(conversation.get_by_text("历史问题资料分类：已确认公开", exact=True)).to_be_visible()
    expect(conversation.get_by_role("button", name="去确认第 1 轮")).to_have_count(0)
    question.fill("第二轮继续问题")
    conversation.get_by_role("button", name="发送问题", exact=True).click()
    expect(conversation.get_by_text("等待执行…", exact=True)).to_be_visible()
    assert worker.run_once()
    expect(conversation.get_by_text(reply.text, exact=True)).to_have_count(2)
    assert [(m.role, m.text) for m in reply.calls[1][0]] == [
        ("user", "第一轮问题😀"),
        ("assistant", reply.text),
    ]
    with subject[4].connect() as conn:
        versions = list(
            conn.scalars(sa.select(turns.c.knowledge_version_id).order_by(turns.c.created_at))
        )
    assert versions == [v1, v2]
    question.fill("尚未发送的草稿")
    page.reload()
    expect(question).to_have_value("尚未发送的草稿", timeout=10000)
    expect(conversation.get_by_text(reply.text, exact=True)).to_have_count(2)
    expect(panel).to_contain_text(str(v2))
    panel.get_by_label("查看轮次").select_option(index=1)
    expect(panel).to_contain_text(str(v1))
    panel.get_by_role("button", name="打开第 1 条来源").click()
    expect(conversation.get_by_role("complementary", name="引用定位")).to_contain_text(str(v1))
    assert conversation.locator("blockquote").inner_text().strip()
    expect(conversation.get_by_role("button", name="查看原版图谱", exact=True)).to_be_visible()
    conversation.get_by_role("button", name="关闭引用").click()
    expect(panel).to_contain_text(str(v1))
    evidence_buttons = conversation.get_by_role("button", name="证据 1（摘要）", exact=True)
    expect(evidence_buttons).to_have_count(2)
    citation = conversation.get_by_role("complementary", name="引用定位")
    evidence_buttons.last.click()
    expect(citation).to_contain_text(str(v2))
    expect(citation).to_contain_text("定位已核验")
    evidence_buttons.first.click()
    expect(citation).to_contain_text(str(v1))
    expect(citation).to_contain_text("定位已核验")
    folder = (
        Path(__file__).resolve().parents[3]
        / "docs/workorders/evidence/task054_research_turns/browser"
    )
    folder.mkdir(exist_ok=True)
    page.screenshot(path=str(folder / "conversation.png"), full_page=True)
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.screenshot(path=str(folder / "conversation-mobile.png"), full_page=True)
    page.close()


@pytest.mark.parametrize("lose_command", [False, True], ids=["received", "lost"])
def test_research_browser_unknown_send_reload_replays_same_command_then_cancel(
    monkeypatch, request, tmp_path, lose_command
):
    from test_incremental_vector_view import EmptyGraph

    page, _, app, client, headers, root = configured_browser(monkeypatch, request)
    engine = request.getfixturevalue("browser_app")[2]
    subject = (client, headers, root, app, engine, None)
    accepted_vector_run.__wrapped__(subject)
    app.state.research_store.files = ImmutableFileStore(tmp_path)
    assert FirstPublicationWorker(app.state.run_store, tmp_path, FakePort, EmptyGraph()).run_once()
    page.reload()
    region = page.get_by_role("region", name="研究会话", exact=True)
    region.get_by_label("研究会话标题").fill("恢复命令")
    region.get_by_role("button", name="创建研究会话", exact=True).click()
    conversation = region.get_by_role("region", name="研究对话", exact=True)
    sent = []

    def lose_first(route):
        sent.append((route.request.headers.get("idempotency-key"), route.request.post_data_json))
        if len(sent) == 1:
            response = route.fetch()
            assert response.status == 202
            route.abort()
        else:
            route.continue_()

    page.route("**/messages", lose_first)
    conversation.get_by_label("研究问题", exact=True).fill("不可重复受理的问题")
    conversation.get_by_role("button", name="发送问题", exact=True).click()
    expect(conversation.get_by_role("button", name="重试发送同一问题")).to_be_visible()
    assert ResearchWorker(app.state.research_store, tmp_path, QueryPort, Reply()).run_once()
    page.reload()
    retry = conversation.get_by_role("button", name="重试发送同一问题")
    expect(retry).to_be_enabled()
    retry.click()
    expect(conversation.get_by_label("研究问题", exact=True)).to_have_value("")
    assert len(sent) == 2 and sent[0] == sent[1]
    with engine.connect() as conn:
        assert conn.scalar(sa.select(sa.func.count()).select_from(turns)) == 1
    # Replaying the receipt requires no new consent. Only the new turn uses history.
    conversation.get_by_role("button", name="去确认第 1 轮").click()
    conversation.get_by_label("问题分类", exact=True).select_option("public")
    conversation.get_by_label("分类依据", exact=True).fill("公开的合成测试问题")
    conversation.get_by_role("button", name="确认问题分类", exact=True).click()
    expect(conversation.get_by_text("历史问题资料分类：已确认公开", exact=True)).to_be_visible()
    conversation.get_by_label("研究问题", exact=True).fill("待取消问题")
    conversation.get_by_role("button", name="发送问题", exact=True).click()
    cancellations = []

    def lose_cancel(route):
        response = route.fetch()
        assert response.status == 200
        cancellations.append(route.request.post_data_json)
        route.abort()

    if lose_command:
        page.route("**/cancel", lose_cancel)
    conversation.get_by_role("button", name="取消本次回复", exact=True).click()
    if lose_command:
        expect(conversation.get_by_role("alert")).to_be_visible()
        conversation.get_by_role("button", name="恢复已保存状态", exact=True).click()
        assert len(cancellations) == 1

    expect(conversation.get_by_text("已取消；部分输出未被采纳。", exact=True)).to_be_visible()
    assert not ResearchWorker(app.state.research_store, tmp_path, QueryPort, Reply()).run_once()
    page.close()


@pytest.mark.parametrize("lose_command", [False, True], ids=["received", "lost"])
def test_research_browser_empty_requires_explicit_consent(
    monkeypatch, request, tmp_path, lose_command
):
    from test_incremental_vector_view import EmptyGraph

    from rpb.adapters.project import projects
    from rpb.adapters.search_terms import load, save

    page, _, app, client, headers, root = configured_browser(monkeypatch, request)
    engine = request.getfixturevalue("browser_app")[2]
    accepted_vector_run.__wrapped__((client, headers, root, app, engine, None))
    assert FirstPublicationWorker(app.state.run_store, tmp_path, FakePort, EmptyGraph()).run_once()
    with engine.begin() as conn:
        project = conn.execute(sa.select(projects)).mappings().one()
        state = load(conn, project)
        for source in state["sources"].values():
            source["classification"]["confirmation_status"] = "unconfirmed"
        save(conn, project, state)
    app.state.research_store.files = ImmutableFileStore(tmp_path)
    page.reload()
    region = page.get_by_role("region", name="研究会话", exact=True)
    region.get_by_label("研究会话标题").fill("无证据确认")
    region.get_by_role("button", name="创建研究会话", exact=True).click()
    conversation = region.get_by_role("region", name="研究对话", exact=True)
    conversation.get_by_label("研究问题", exact=True).fill("需要明确选择的问题")
    conversation.get_by_role("button", name="发送问题", exact=True).click()
    expect(conversation.get_by_text("等待执行…", exact=True)).to_be_visible()
    provider = Reply()
    worker = ResearchWorker(app.state.research_store, tmp_path, QueryPort, provider)
    assert worker.run_once() and not provider.calls
    conversation.get_by_role("button", name="查看无证据继续说明", exact=True).click()
    confirm = conversation.get_by_role("button", name="确认无证据继续", exact=True)
    expect(confirm).to_be_disabled()
    conversation.get_by_label("我已了解，本次按无证据普通回复继续").check()
    confirmations = []

    def lose_continue(route):
        response = route.fetch()
        assert response.status == 202
        confirmations.append(route.request.post_data_json)
        route.abort()

    if lose_command:
        page.route("**/continue-without-evidence", lose_continue)
    confirm.click()
    if lose_command:
        expect(conversation.get_by_role("alert")).to_be_visible()
        conversation.get_by_role("button", name="恢复已保存状态", exact=True).click()
        assert len(confirmations) == 1
    expect(conversation.get_by_text("等待执行…", exact=True)).to_be_visible()
    assert worker.run_once()
    expect(conversation.get_by_text(provider.text, exact=True)).to_be_visible()
    panel = conversation.get_by_role("complementary", name="本轮依据")
    expect(panel).to_contain_text("无引用上下文")
    expect(conversation.get_by_text("无项目证据的普通回复", exact=True)).to_be_visible()
    expect(conversation.get_by_role("button", name=re.compile("^证据 "))).to_have_count(0)
    page.close()


def test_research_browser_downloads_original_pdf(monkeypatch, request, tmp_path):
    from test_incremental_vector_view import EmptyGraph
    from test_ingestion_preview import accepted_full_text_run

    page, _, app, client, headers, root = configured_browser(monkeypatch, request)
    subject = (client, headers, root, app, request.getfixturevalue("browser_app")[2], None)
    accepted = accepted_full_text_run.__wrapped__(subject)
    app.state.research_store.files = ImmutableFileStore(tmp_path)
    assert FirstPublicationWorker(app.state.run_store, tmp_path, FakePort, EmptyGraph()).run_once()
    page.reload()
    region = page.get_by_role("region", name="研究会话", exact=True)
    region.get_by_label("研究会话标题").fill("原版文件")
    region.get_by_role("button", name="创建研究会话", exact=True).click()
    conversation = region.get_by_role("region", name="研究对话", exact=True)
    conversation.get_by_label("研究问题", exact=True).fill("下载原文")
    conversation.get_by_role("button", name="发送问题", exact=True).click()
    expect(conversation.get_by_text("等待执行…", exact=True)).to_be_visible()
    reply = Reply()
    assert ResearchWorker(app.state.research_store, tmp_path, QueryPort, reply).run_once()
    expect(conversation.get_by_text(reply.text, exact=True)).to_be_visible(timeout=10000)
    conversation.get_by_role("button", name="证据 1", exact=True).click()
    conversation.get_by_role("button", name="读取原版文件", exact=True).click()
    with page.expect_download() as pending:
        conversation.get_by_role("link", name="下载已授权原版文件", exact=True).click()
    download = pending.value
    assert download.failure() is None
    assert Path(download.path()).read_bytes() == accepted[2]
    page.close()
