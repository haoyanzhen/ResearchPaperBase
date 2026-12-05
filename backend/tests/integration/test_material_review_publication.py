"""Follow a real published TXT citation through the browser with controlled providers."""

from pathlib import Path

from playwright.sync_api import expect
from test_browser_business import browser_app as browser_app
from test_browser_runs import configured_browser
from test_incremental_vector_view import EmptyGraph
from test_ingestion_preview import FakePort
from test_research_worker import QueryPort, Reply

from rpb.adapters import review_generation as g
from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.review_worker import ReviewWorker
from rpb.adapters.run_worker import RunWorker
from rpb.adapters.txt_supplements import prepare_one


def test_browser_material_publication_review(monkeypatch, request, tmp_path):
    page, run, app, client, headers, root = configured_browser(monkeypatch, request)
    engine = request.getfixturevalue("browser_app")[2]
    publisher = FirstPublicationWorker(app.state.run_store, tmp_path, FakePort, EmptyGraph())
    app.state.research_store.files = ImmutableFileStore(tmp_path)
    panel = page.get_by_role("region", name="TXT 补充资料")
    sentence = "观测记录表明低温组的读数升高。"
    raw = b"\xef\xbb\xbf" + sentence.encode()

    def upload(title, raw):
        panel.get_by_label("文件", exact=True).set_input_files(
            {"name": "observations.txt", "mimeType": "text/plain", "buffer": raw}
        )
        panel.get_by_label("上传标题").fill(title)
        panel.get_by_role("button", name="上传资料").click()
        expect(panel.get_by_role("status")).to_contain_text("资料已上传")
        assert prepare_one(engine)
        panel.get_by_role("button", name=title, exact=True).click()
        expect(panel.get_by_role("group", name="资料文件分类")).to_be_visible(timeout=5000)
        panel.get_by_label("文件分类", exact=True).select_option("public")
        panel.get_by_label("分类依据").fill("公开的合成观测记录")
        panel.get_by_role("button", name="保存资料文件分类").click()
        expect(panel.get_by_role("status")).to_have_text("资料文件分类已保存。")
        panel.get_by_role("button", name="确认资料", exact=True).click()
        expect(panel.get_by_role("status")).to_have_text("资料已确认。")

    def publish_input(title, raw, summary, duplicate=False):
        upload(title, raw)
        if duplicate:
            upload(title + ".TXT", raw)
        run.get_by_role("button", name="加载可选资料").click()
        run.get_by_label(title, exact=True).check()
        if duplicate:
            run.get_by_label(title + ".TXT", exact=True).check()
        run.get_by_role("button", name="启动资料构建").click()
        expect(run.get_by_role("heading", name="排队中")).to_be_visible()
        assert RunWorker(app.state.run_store, object()).run_once()
        run.get_by_role("button", name="刷新运行与配置").click()
        run.get_by_role("button", name="确认处理结果").click()
        run.get_by_label("重要信息摘要").fill(summary)
        run.get_by_label("项目相关性要点（每行一条）").fill("记录温度影响")
        run.get_by_role("button", name="保存资料分析").click()
        run.get_by_role("button", name="确认有效分析（失败项不纳入）").click()
        run.get_by_role("button", name="确认资料入库").click()
        expect(run.get_by_role("heading", name="正在构建知识版本")).to_be_visible()
        assert publisher.run_once()

    publish_input("低温观测", raw, sentence, duplicate=True)
    version = client.get(root).json()["data"]["default_knowledge_version_id"]
    assert version
    page.reload()
    expect(panel.get_by_text("重复，已记录来源", exact=True)).to_be_visible()
    run.get_by_role("button", name="加载可选资料").click()
    expect(run.get_by_label("低温观测.TXT", exact=True)).to_have_count(0)
    region = page.get_by_role("region", name="主题综述", exact=True)
    region.get_by_label("综述主题").fill("低温观测")
    region.get_by_label("综述范围").fill("观测读数")
    region.get_by_label("写作要求").fill("引用原句")
    with page.expect_response(
        lambda r: r.request.method == "POST" and r.url.endswith(root + "/review-runs")
    ) as accepted:
        region.get_by_role("button", name="生成大纲", exact=True).click()
    assert accepted.value.status == 202
    region.get_by_text("综述简报资料分类：尚未确认", exact=True).click()
    region.get_by_label("简报分类", exact=True).select_option("public")
    region.get_by_label("分类依据", exact=True).fill("合成公开资料")
    region.get_by_role("button", name="确认简报分类").click()
    expect(region.get_by_text("综述简报资料分类：已确认公开", exact=True)).to_be_visible()

    class Model(Reply):
        def review_proposal(self, config, model, secret, query, evidence, authorize, system):
            with authorize():
                if system == g.OUTLINE:
                    return {
                        "expanded_brief": {
                            "topic": "低温观测",
                            "scope": "实验记录",
                            "background": "低温样本",
                        },
                        "title": "观测综述",
                        "abstract_prompt": "总结读数",
                        "chapters": [
                            {
                                "title": "观测",
                                "type": "背景",
                                "required": True,
                                "key_points": ["读数"],
                            }
                        ],
                    }
                if system == g.OUTLINE_ASSESS:
                    return {
                        "chapters": [
                            {
                                "support_summary": "已定位观测",
                                "support_passages": ["P1"],
                                "suggestion": "核对读数",
                                "low_support": False,
                            }
                        ],
                        "issues": [],
                    }
                if system == g.CHAPTER:
                    return {"paragraphs": [{"text": "低温组读数升高。", "passages": ["P1"]}]}
                assert system == g.CHAPTER_ASSESS
                return {"issues": []}

    worker = ReviewWorker(app.state.review_store, tmp_path, QueryPort, Model())
    assert worker.run_once()
    task = client.get(accepted.value.json()["data"]["task"]["status_url"]).json()["data"]
    assert task["execution_status"] == "succeeded", task
    region.get_by_role("button", name="确认大纲", exact=True).click()
    dialog = page.get_by_role("dialog", name="大纲确认")
    for risk in dialog.get_by_role("checkbox").all():
        risk.check()
    dialog.get_by_role("button", name="确认并开始写作").click()
    region.get_by_role("button", name="打开章节 观测").click()
    with page.expect_response(
        lambda r: r.request.method == "POST" and r.url.endswith("/generate")
    ) as generated:
        region.get_by_role("button", name="生成章节草稿").click()
    assert generated.value.status == 202
    assert worker.run_once()
    task = client.get(generated.value.json()["data"]["status_url"]).json()["data"]
    assert task["execution_status"] == "succeeded", task
    refs = region.get_by_role("region", name="章节引用", exact=True)
    with page.expect_response(lambda r: "/evidence/" in r.url) as original:
        refs.get_by_role("button", name="查看章节引用 [1]").click()
    ref = original.value.json()["data"]
    assert ref["knowledge_version_id"] == version and ref["asset_kind"] == "material"
    assert ref["excerpt"] == sentence
    expect(refs.get_by_text(sentence, exact=True)).to_be_visible()
    refs.get_by_role("button", name="读取章节引用原版文件").click()
    with page.expect_download() as download:
        refs.get_by_role("link", name="下载章节引用原版文件").click()
    assert Path(download.value.path()).read_bytes() == raw
    from uuid import UUID

    import sqlalchemy as sa

    from rpb.adapters.knowledge_paper_tables import objects

    with engine.connect() as conn:
        attempt = conn.scalar(
            sa.select(objects.c.attempt_id).where(objects.c.id == UUID(ref["document_asset_id"]))
        )
    original_path = tmp_path / ref["project_id"] / str(attempt) / ref["document_asset_id"]
    from uuid import uuid4

    from test_incremental_vector_view import second_preview
    from test_paper_screening import classify
    from test_search_terms import post

    topic = client.get(root + "/construction-workspace").json()["data"]["topic_source"]["source_id"]
    headers["X-CSRF-Token"] = client.get("/api/v1/auth/csrf").json()["data"]["csrf_token"]
    classify(client, headers, root, topic)
    term = client.get(root + "/construction-workspace/search-terms").json()["data"]["items"][0]
    config = client.get("/api/v1/me/model-selection").json()["data"]["selection"]
    url, _ = second_preview(
        client,
        headers,
        root,
        app.state.run_store,
        engine,
        {
            "selected_terms": [
                {"term_id": term["id"], "confirmed_revision": term["confirmed_revision"]}
            ],
            "retrieval_range": {"published_from": None, "published_until": None},
            "result_limit_per_source": 100,
            "model_selection": config,
            "graph_mode": "incremental",
        },
    )
    wait = client.get(url + "/ingestion-preview").json()["data"]["waiting_item"]
    proof = wait["confirmation"]
    response = post(
        client,
        headers,
        url + "/waiting-items/" + wait["id"] + "/confirm",
        {
            **{
                k: proof[k]
                for k in ("subject_revision", "candidate_revision", "confirmation_token")
            },
            "expected_revision": wait["revision"],
            "acknowledged_risk_ids": ["ABSTRACT_ONLY"],
        },
        str(uuid4()),
    )
    assert response.status_code == 200, response.text
    assert publisher.run_once()
    mixed = client.get(root).json()["data"]["default_knowledge_version_id"]
    assert mixed and mixed != version
    publish_input("后续观测", b"Second observation.", "第二份资料")
    second_version = client.get(root).json()["data"]["default_knowledge_version_id"]
    assert second_version and second_version != version
    from rpb.adapters.knowledge_tables import versions

    with engine.connect() as conn:
        first_manifest = conn.scalar(
            sa.select(versions.c.manifest).where(versions.c.id == UUID(version))
        )
        second_manifest = conn.scalar(
            sa.select(versions.c.manifest).where(versions.c.id == UUID(second_version))
        )
    assert len(first_manifest["materials"]) == 1
    assert second_version != mixed
    assert len(second_manifest["papers"]) == 1
    assert len(second_manifest["materials"]) == 2
    assert first_manifest["materials"][0] in second_manifest["materials"]
    old = client.get(root + "/evidence/" + ref["id"], params={"knowledge_version_id": version})
    assert old.json()["data"]["excerpt"] == sentence
    newest = next(m for m in second_manifest["materials"] if m not in first_manifest["materials"])
    new_file = root + "/files/" + newest["objects"]["file"] + "/download"
    assert (
        client.get(new_file, params={"knowledge_version_id": second_version}).content
        == b"Second observation."
    )
    assert client.get(new_file, params={"knowledge_version_id": version}).status_code == 409
    old_file = root + "/files/" + ref["document_asset_id"] + "/download"
    assert client.get(old_file, params={"knowledge_version_id": version}).content == raw
    original_path.unlink()
    gone = client.get(root + "/evidence/" + ref["id"], params={"knowledge_version_id": version})
    assert gone.status_code == 410
    publish_input("缺件验证", b"Third observation.", "第三份资料")
    assert client.get(root).json()["data"]["default_knowledge_version_id"] == second_version
    latest_run = client.get(root + "/construction-runs").json()["data"]["items"][0]
    assert latest_run["status"] == "failed"
