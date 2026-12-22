"""Follow a published static-material citation through the browser with controlled providers."""

import json
from html import escape
from pathlib import Path
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from jsonschema import Draft202012Validator, FormatChecker
from playwright.sync_api import expect
from test_account_auth import SPEC
from test_browser_business import browser_app as browser_app
from test_browser_runs import configured_browser
from test_incremental_vector_view import EmptyGraph
from test_ingestion_preview import FakePort
from test_notebook_material import notebook_file, notebook_markdown
from test_pdf_material import material_pdf_file
from test_research_worker import QueryPort, Reply

from rpb.adapters import review_generation as g
from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.knowledge_paper_tables import objects
from rpb.adapters.review_worker import ReviewWorker
from rpb.adapters.run_worker import RunWorker
from rpb.adapters.txt_supplements import prepare_one


@pytest.mark.parametrize(
    "extension",
    ["txt", "md", "rst", "html", "htm", "json", "yaml", "yml", "toml", "ipynb", "py", "pdf"],
)
def test_browser_material_publication_review(monkeypatch, request, tmp_path, extension):
    page, run, app, client, headers, root = configured_browser(monkeypatch, request)
    engine = request.getfixturevalue("browser_app")[2]
    publisher = FirstPublicationWorker(app.state.run_store, tmp_path, FakePort, EmptyGraph())
    app.state.research_store.files = ImmutableFileStore(tmp_path)
    panel = page.get_by_role("region", name="文本补充资料")
    file_input = panel.get_by_label("文件", exact=True)
    media_types = {
        "txt": "text/plain",
        "md": "text/markdown",
        "rst": "text/x-rst",
        "html": "text/html",
        "htm": "text/html",
        "json": "application/json",
        "yaml": "application/yaml",
        "yml": "application/yaml",
        "toml": "application/toml",
        "ipynb": "application/x-ipynb+json",
        "py": "application/octet-stream",
        "pdf": "application/pdf",
    }
    accepted_types = file_input.get_attribute("accept").split(",")
    assert f".{extension}" in accepted_types
    if extension != "py":
        assert media_types[extension] in accepted_types
    html_document = extension in {"html", "htm"}
    yaml_document = extension in {"yaml", "yml"}
    alternate_format = {
        "html": "htm",
        "htm": "html",
        "json": "json",
        "yaml": "yml",
        "yml": "yaml",
        "toml": "toml",
        "ipynb": "ipynb",
        "py": "py",
        "pdf": "pdf",
    }.get(extension, "txt")
    external = "https://example.invalid/observation-image"
    sentence = "观测记录表明低温组的读数升高。"
    excerpts = {
        "txt": sentence,
        "md": f"观测记录表明**低温组**的读数升高，见 ![示意图]({external})。",
        "rst": f'观测记录表明 **低温组** 的读数升高，见 <img src="{external}">。',
        "json": json.dumps(
            {"观测": sentence, "$ref": external, "value": 9007199254740993}, ensure_ascii=False
        ),
        "toml": (
            f'[observations]\r\n"观测" = "{sentence}"\r\nsource = "{external}"\r\nvalue = 1_000'
        ),
        "ipynb": f"观测记录见 ![示意]({external})，低温组的读数升高。",
        "py": f"# coding: gb18030\r\n# {sentence}",
        "pdf": "The sample stayed stable at low temperatures.",
    }
    if yaml_document:
        excerpts[extension] = f"# 原件\r\n观测: {sentence}"
    excerpt = (
        f'观测记录表明低温组的读数升高，见 <img src="{external}">。'
        if html_document
        else excerpts[extension]
    )
    source_text = excerpt
    if extension == "pdf":
        source_text += "\nA later page records the calibration settings.\n"
    if yaml_document:
        source_text += f"\r\nsource: {external}"
    if extension == "md":
        source_text += "\r\n\r\n附注：原件保留。"
    if extension == "rst":
        source_text += (
            f"\r\n\r\n.. image:: {external}\r\n\r\n"
            f'.. raw:: html\r\n\r\n   <img src="{external}">\r\n'
        )
    if html_document:
        source_text += "\n\n附注：原件保留。"
        original = (
            "<!doctype html>\r\n<html><head><title>原件标题</title></head><body>"
            f"<p>{escape(excerpt)}</p>"
            f'<img src="{external}"><script src="{external}">隐藏脚本正文</script>'
            "<p hidden>隐藏段落</p><p>附注：原件保留。</p></body></html>"
        )
    elif extension == "ipynb":
        cell_source = excerpt
        original = notebook_file(
            {
                **notebook_markdown(cell_source),
                "attachments": {"unused.png": {"image/png": "aGVsbG8="}},
            },
        )
        excerpt = f"[单元格 1 · Markdown]\n{cell_source}"
        source_text = excerpt
    else:
        original = source_text
    if extension == "pdf":
        raw = material_pdf_file(None, excerpt, "A later page records the calibration settings.")
    else:
        raw = (
            original.encode("gb18030") if extension == "py" else b"\xef\xbb\xbf" + original.encode()
        )
    external_requests = []
    page.route(external, lambda route: (external_requests.append(route.request.url), route.abort()))

    def observation(text):
        if extension == "pdf":
            return material_pdf_file(text.encode("ascii", "backslashreplace").decode("ascii"))
        if extension == "json":
            return json.dumps({"观测": text}, ensure_ascii=False).encode()
        if yaml_document:
            return f"观测: {text}\r\n".encode()
        if extension == "toml":
            return f'[observations]\r\n"观测" = "{text}"\r\n'.encode()
        if extension == "ipynb":
            return notebook_file(notebook_markdown(text)).encode()
        if extension == "py":
            return f"# {text}\nreading = 42\n".encode()
        return (f"<p>{escape(text)}</p>" if html_document else text).encode()

    def upload(title, raw, *, confirm=True, suffix=extension):
        file_input.set_input_files(
            {
                "name": f"observations.{suffix}",
                "mimeType": media_types[suffix],
                "buffer": raw,
            }
        )
        panel.get_by_label("上传标题").fill(title)
        panel.get_by_role("button", name="上传资料").click()
        expect(panel.get_by_role("status")).to_contain_text("资料已上传")
        assert prepare_one(engine)
        panel.get_by_role("button", name=title, exact=True).last.click()
        expect(panel.get_by_label("资料标题")).to_have_value(title)
        if extension == "ipynb" and b'"attachments"' in raw:
            expect(
                panel.get_by_text("Notebook 已省略富媒体、附件或不支持的单元格与输出。")
            ).to_be_visible()
        classification = panel.get_by_role("group", name="资料文件分类")
        expect(classification.get_by_text("使用模型处理该文件前须确认分类")).to_be_visible()
        classification.get_by_label("文件分类", exact=True).select_option("public")
        classification.get_by_label("分类依据").fill("公开的合成观测记录")
        classification.get_by_role("button", name="保存资料文件分类").click()
        expect(panel.get_by_role("status")).to_have_text("资料文件分类已保存。")
        expect(classification.get_by_text("当前分类已确认")).to_be_visible()
        expect(classification.get_by_label("文件分类", exact=True)).to_have_value("public")
        if confirm:
            panel.get_by_role("button", name="确认资料", exact=True).click()
            expect(panel.get_by_role("status")).to_have_text("资料已确认。")

    def publish_input(title, raw, summary, duplicate=False):
        upload(title, raw)
        alternate_title = title + "." + alternate_format.upper()
        if duplicate:
            alternate = raw.replace(b"<p>", b"<p class='synthetic'>") if html_document else raw
            if extension == "ipynb":
                alternate = notebook_file(notebook_markdown(cell_source)).encode()
            upload(alternate_title, alternate, suffix=alternate_format)
        publish_confirmed(title, summary, alternate_title if duplicate else None)

    def publish_confirmed(title, summary, alternative=None, after_queue=None):
        run.get_by_role("button", name="加载可选资料").click()
        run.get_by_label(title, exact=True).check()
        if alternative:
            run.get_by_label(alternative, exact=True).check()
        run.get_by_role("button", name="启动资料构建").click()
        expect(run.get_by_role("heading", name="排队中")).to_be_visible()
        if after_queue:
            after_queue()
        assert RunWorker(app.state.run_store, object()).run_once()
        run.get_by_role("button", name="刷新运行与配置").click()
        run.get_by_role("button", name="确认处理结果").click()
        run.get_by_label("重要信息摘要").fill(summary)
        run.get_by_label("项目相关性要点（每行一条）").fill("记录温度影响")
        run.get_by_role("button", name="保存资料分析").click()
        run.get_by_role("button", name="确认有效分析（失败项不纳入）").click()
        accept_ingestion = run.get_by_role("button", name="确认资料入库")
        expect(accept_ingestion).to_be_enabled()
        with page.expect_response(
            lambda response: (
                response.request.method == "POST"
                and "/waiting-items/" in response.url
                and response.url.endswith("/confirm")
            )
        ) as confirmation:
            accept_ingestion.click()
        assert confirmation.value.status == 200, confirmation.value.text()
        confirmed_run = confirmation.value.json()["data"]["run"]
        assert confirmed_run["status"] == "running", confirmed_run
        expect(run.get_by_role("heading", name="正在构建知识版本")).to_be_visible()
        assert publisher.run_once()

    publish_input("低温观测", raw, sentence, duplicate=True)
    version = client.get(root).json()["data"]["default_knowledge_version_id"]
    assert version
    page.reload()
    expect(panel.get_by_text("重复，已记录来源", exact=True)).to_be_visible()
    run.get_by_role("button", name="加载可选资料").click()
    expect(run.get_by_label("低温观测." + alternate_format.upper(), exact=True)).to_have_count(0)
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
        refs.get_by_role("button", name="查看章节引用 [1 p1]", exact=True).click()
    ref = original.value.json()["data"]
    assert ref["knowledge_version_id"] == version and ref["asset_kind"] == "material"
    assert ref["excerpt"] == excerpt
    locator = ref["locator"]
    assert source_text[locator["start_offset"] : locator["end_offset"]] == excerpt
    expect(refs.get_by_text(excerpt, exact=True)).to_be_visible()
    if extension == "pdf":
        from rpb.adapters import knowledge_object_stage

        assert ref["source_pages"] == [2]
        Draft202012Validator(
            {
                "$ref": "#/components/schemas/ResolvedPublishedEvidence",
                "components": SPEC["components"],
            },
            format_checker=FormatChecker(),
        ).validate(ref)
        expect(refs.get_by_text("PDF 原页 2", exact=True)).to_be_visible()
        row = objects.c.id == UUID(ref["target"]["text_revision_id"])
        with engine.connect() as conn:
            ranges = conn.scalar(sa.select(objects.c.locators).where(row))
        wrong = [ranges[0] | {"page": 1}, *ranges[1:]]
        with pytest.raises(sa.exc.ProgrammingError, match="immutable knowledge artifact"):
            with engine.begin() as conn:
                conn.execute(objects.update().where(row).values(locators=wrong))
        old_evidence = root + "/evidence/" + ref["id"]
        with monkeypatch.context() as locally:
            locally.setattr(knowledge_object_stage, "validated_locators", lambda *_: wrong)
            assert (
                client.get(old_evidence, params={"knowledge_version_id": version}).status_code
                == 410
            )
    expect(refs.locator("blockquote img")).to_have_count(0)
    refs.get_by_role("button", name="读取章节引用原版文件").click()
    with page.expect_download() as download:
        refs.get_by_role("link", name="下载章节引用原版文件").click()
    assert Path(download.value.path()).read_bytes() == raw
    assert download.value.suggested_filename.endswith("." + extension)
    assert not external_requests
    with engine.connect() as conn:
        attempt = conn.scalar(
            sa.select(objects.c.attempt_id).where(objects.c.id == UUID(ref["document_asset_id"]))
        )
    original_path = tmp_path / ref["project_id"] / str(attempt) / ref["document_asset_id"]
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
    second_bytes = observation("Second observation.")
    publish_input("后续观测", second_bytes, "第二份资料")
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
    if extension == "ipynb":
        from rpb.adapters.knowledge_paper_tables import material_revisions

        with engine.connect() as conn:
            content = conn.scalar(
                sa.select(material_revisions.c.content).where(
                    material_revisions.c.id
                    == UUID(first_manifest["materials"][0]["asset_revision"])
                )
            )
        [span] = content["notebook_spans"]
        assert (span["cell"], span["kind"], span["output"]) == (1, "markdown", None)
        assert source_text[span["start_offset"] : span["end_offset"]] == cell_source
    published = client.get(root + "/materials", params={"knowledge_version_id": version}).json()[
        "data"
    ]["items"][0]
    assert published["content_format"] == extension
    assert "notebook_spans" not in published
    assert "pdf_page_map_digest" not in published
    assert second_version != mixed
    assert len(second_manifest["papers"]) == 1
    assert len(second_manifest["materials"]) == 2
    assert first_manifest["materials"][0] in second_manifest["materials"]
    old = client.get(root + "/evidence/" + ref["id"], params={"knowledge_version_id": version})
    assert old.json()["data"]["excerpt"] == excerpt
    newest = next(m for m in second_manifest["materials"] if m not in first_manifest["materials"])
    new_file = root + "/files/" + newest["objects"]["file"] + "/download"
    assert (
        client.get(new_file, params={"knowledge_version_id": second_version}).content
        == second_bytes
    )
    assert client.get(new_file, params={"knowledge_version_id": version}).status_code == 409
    old_file = root + "/files/" + ref["document_asset_id"] + "/download"
    original_file = client.get(old_file, params={"knowledge_version_id": version})
    assert original_file.content == raw
    media_type = media_types[extension]
    if media_type.startswith("text/"):
        media_type += "; charset=utf-8"
    assert original_file.headers["content-type"] == media_type
    assert original_file.headers["x-content-type-options"] == "nosniff"
    assert original_file.headers["cache-control"] == "no-store"
    if html_document:
        assert original_file.headers["Content-Security-Policy"] == "sandbox; default-src 'none'"

    original_path.unlink()
    gone = client.get(root + "/evidence/" + ref["id"], params={"knowledge_version_id": version})
    assert gone.status_code == 410
    publish_input("缺件验证", observation("Third observation."), "第三份资料")
    assert client.get(root).json()["data"]["default_knowledge_version_id"] == second_version
    latest_run = client.get(root + "/construction-runs").json()["data"]["items"][0]
    assert latest_run["status"] == "failed"

    from rpb.adapters.knowledge_build_tables import chunks, embeddings, graph_nodes, vector_members

    material_list = root + "/materials"
    first_page = client.get(material_list, params={"page_size": 1}).json()
    cursor = first_page["meta"]["next_cursor"]
    assert cursor and first_page["data"]["knowledge_version_id"] == second_version
    removed_asset = first_manifest["materials"][0]
    retained_asset = newest
    cw = root + "/construction-workspace"

    def removal_command(url, body):
        headers["X-CSRF-Token"] = client.get("/api/v1/auth/csrf").json()["data"]["csrf_token"]
        return post(client, headers, url, body, str(uuid4()))

    workspace_revision = client.get(cw).json()["data"]["revision"]
    preview_url = cw + "/association-clear-preview"
    confirm_url = cw + "/association-clear-confirm"
    assert (
        removal_command(
            preview_url,
            {
                "expected_revision": workspace_revision,
                "selection": {
                    "scope": "selected",
                    "targets": [{"kind": "paper", "id": removed_asset["asset_id"]}],
                },
            },
        ).status_code
        == 404
    )
    paper_clear = removal_command(
        preview_url,
        {"expected_revision": workspace_revision, "selection": {"scope": "all", "kind": "paper"}},
    ).json()["data"]
    paper_removal = removal_command(
        confirm_url,
        {
            "expected_revision": workspace_revision,
            "confirmation_token": paper_clear["confirmation_token"],
            "acknowledged_risk_ids": [risk["id"] for risk in paper_clear["risks"]],
        },
    )
    assert paper_removal.status_code == 202
    assert publisher.run_once()
    paper_removal_id = paper_removal.json()["data"]["run"]["id"]
    assert (
        client.get(root + "/construction-runs/" + paper_removal_id).json()["data"]["status"]
        == "failed"
    )
    assert client.get(root).json()["data"]["default_knowledge_version_id"] == second_version
    original_path.write_bytes(raw)

    upload(
        "本轮待取消资料",
        observation("Unpublished observation."),
    )
    supplements = client.get(cw + "/supplements").json()["data"]["items"]
    unfinished = next(item for item in supplements if item["title"] == "本轮待取消资料")
    run.get_by_role("button", name="加载可选资料").click()
    run.get_by_label("本轮待取消资料", exact=True).check()
    run.get_by_role("button", name="启动资料构建").click()
    expect(run.get_by_role("heading", name="排队中")).to_be_visible()
    assert RunWorker(app.state.run_store, object()).run_once()
    run.get_by_role("button", name="刷新运行与配置").click()
    latest = client.get(root + "/construction-runs").json()["data"]["items"][0]
    assert latest["status"] == "waiting_user"

    with page.expect_response(lambda r: r.url.endswith(preview_url)) as preview:
        run.get_by_role("button", name="加载当前版本全部成员", exact=True).click()
        run.get_by_label("资料 · 低温观测", exact=True).check()
        run.get_by_role("button", name="预览移除所选成员").click()
    assert preview.value.status == 200
    info = preview.value.json()["data"]
    assert info["targets"] == [
        {
            "kind": "material",
            "id": removed_asset["asset_id"],
            "asset_revision": removed_asset["asset_revision"],
        }
    ]
    assert info["will_be_empty"] is False
    (conflict,) = info["conflicting_runs"]
    assert conflict["run_id"] == latest["id"]
    assert unfinished["id"] in conflict["reason"]
    with page.expect_response(lambda r: r.url.endswith(confirm_url)) as confirmed:
        run.get_by_role("button", name="确认以上范围并启动移除构建").click()
    assert confirmed.value.status == 202
    removal_id = confirmed.value.json()["data"]["run"]["id"]
    assert client.get(root).json()["data"]["default_knowledge_version_id"] == second_version
    assert (
        client.get(root + "/construction-runs/" + latest["id"]).json()["data"]["status"]
        == "cancelled"
    )
    assert client.get(cw + "/supplements/" + unfinished["id"]).status_code == 404

    read = ImmutableFileStore.read

    def forbid_removed_evidence(self, project, attempt, oid, expected):
        assert str(oid) not in removed_asset["objects"].values()
        return read(self, project, attempt, oid, expected)

    with monkeypatch.context() as context:
        context.setattr(ImmutableFileStore, "read", forbid_removed_evidence)
        assert publisher.run_once()
    assert (
        client.get(root + "/construction-runs/" + removal_id).json()["data"]["status"]
        == "succeeded"
    )
    removal_version = client.get(root).json()["data"]["default_knowledge_version_id"]
    assert removal_version != second_version
    last_page = client.get(material_list, params={"cursor": cursor}).json()
    assert last_page["data"]["knowledge_version_id"] == second_version
    assert {i["id"] for i in first_page["data"]["items"] + last_page["data"]["items"]} == {
        removed_asset["asset_id"],
        retained_asset["asset_id"],
    }
    assert (
        client.get(
            material_list,
            params={
                "knowledge_version_id": removal_version,
                "cursor": cursor,
            },
        ).status_code
        == 400
    )
    current_materials = client.get(material_list).json()["data"]
    assert current_materials["knowledge_version_id"] == removal_version
    assert [i["id"] for i in current_materials["items"]] == [retained_asset["asset_id"]]
    assert client.get(old_file, params={"knowledge_version_id": removal_version}).status_code == 409
    assert client.get(old_file, params={"knowledge_version_id": version}).content == raw
    assert (
        client.get(
            root + "/evidence/" + ref["id"], params={"knowledge_version_id": version}
        ).json()["data"]["excerpt"]
        == excerpt
    )
    assert (
        client.get(new_file, params={"knowledge_version_id": removal_version}).content
        == second_bytes
    )

    with engine.connect() as conn:
        kept = conn.scalar(
            sa.select(versions.c.manifest).where(versions.c.id == UUID(removal_version))
        )
        assert kept["papers"] == second_manifest["papers"]
        assert kept["materials"] == [retained_asset]
        kept_revisions = {UUID(r["paper_revision_id"]) for r in kept["papers"]} | {
            UUID(retained_asset["asset_revision"])
        }
        assert (
            set(
                conn.scalars(
                    sa.select(chunks.c.asset_revision)
                    .select_from(
                        vector_members.join(
                            embeddings, vector_members.c.embedding_id == embeddings.c.id
                        ).join(chunks, chunks.c.id == embeddings.c.chunk_id)
                    )
                    .where(vector_members.c.view_id == UUID(kept["vector_view_id"]))
                )
            )
            == kept_revisions
        )
        material_nodes = set(
            conn.scalars(
                sa.select(graph_nodes.c.identity_key).where(
                    graph_nodes.c.view_id == UUID(kept["graph_view_id"]),
                    graph_nodes.c.kind == "material",
                )
            )
        )
        assert material_nodes == {
            retained_asset["asset_id"] + ":" + retained_asset["asset_revision"]
        }

    confirm_body = {
        "expected_revision": workspace_revision,
        "confirmation_token": info["confirmation_token"],
        "acknowledged_risk_ids": [risk["id"] for risk in info["risks"]],
    }
    assert removal_command(confirm_url, confirm_body).json()["data"]["run"]["id"] == removal_id
    assert not publisher.run_once()

    # Clear materials first, then the retained paper to publish an empty view.
    for kind in ("material", "all"):
        workspace_revision = client.get(cw).json()["data"]["revision"]
        info = removal_command(
            preview_url,
            {
                "expected_revision": workspace_revision,
                "selection": {"scope": "all", "kind": kind},
            },
        ).json()["data"]
        assert info["will_be_empty"] == (kind == "all")
        accepted = removal_command(
            confirm_url,
            {
                "expected_revision": workspace_revision,
                "confirmation_token": info["confirmation_token"],
                "acknowledged_risk_ids": [risk["id"] for risk in info["risks"]],
            },
        )
        assert accepted.status_code == 202
        assert publisher.run_once()
        result = client.get(root).json()["data"]["default_knowledge_version_id"]
        assert result != removal_version
        assert client.get(material_list).json()["data"]["items"] == []
        assert bool(client.get(root + "/papers").json()["data"]["items"]) == (kind == "material")
    assert client.get(old_file, params={"knowledge_version_id": version}).content == raw

    options_url = cw + "/pending-revisions"
    option_result = client.get(options_url, params={"reimport_only": True, "page_size": 1}).json()
    option_cursor = option_result["meta"]["next_cursor"]
    assert option_cursor
    assert (
        client.get(
            options_url.replace(ref["project_id"], str(uuid4())), params={"reimport_only": True}
        ).status_code
        == 404
    )
    rest = client.get(options_url, params={"reimport_only": True, "cursor": option_cursor}).json()
    reimport_options = option_result["data"]["items"] + rest["data"]["items"]
    assert {item["reimport_target"]["asset_id"] for item in reimport_options} == {
        removed_asset["asset_id"],
        retained_asset["asset_id"],
    }
    assert client.get(options_url, params={"cursor": option_cursor}).status_code == 400

    # A new upload with a matching historical title requires fresh positive consent.
    corrected = observation("低温组的读数经过校正后没有变化。")
    upload("低温观测", corrected, confirm=False)
    expect(panel.get_by_text("曾移除的资料：低温观测", exact=False)).to_be_visible()
    option = next(
        item
        for item in client.get(cw + "/supplements").json()["data"]["items"]
        if item["title"] == "低温观测" and item["inclusion_status"] == "pending"
    )
    item_url = cw + "/supplements/" + option["id"]
    item = client.get(item_url).json()["data"]
    proof = item["confirmations"][0]
    assert "confirmed_reimport" not in item
    assert (
        removal_command(
            item_url + "/confirm",
            {
                "expected_revision": item["revision"],
                "confirmation_token": proof["confirmation_token"],
                "acknowledged_risk_ids": [],
            },
        ).status_code
        == 409
    )
    assert (
        removal_command(
            root + "/construction-runs",
            {
                "mode": "revision_only",
                "supplement_ids": [item["id"]],
                "model_selection": config,
            },
        ).status_code
        == 409
    )
    panel.get_by_role("button", name="确认重新纳入", exact=True).click()
    expect(panel.get_by_role("status")).to_contain_text("已确认重新纳入")
    assert client.get(material_list).json()["data"]["items"] == []

    # A second accepted request for this identity cannot revive it after the first publishes.
    upload("竞争重导", observation("Another proposed correction."), confirm=False)
    panel.get_by_role("button", name="选择已移除资料").click()
    panel.get_by_label("历史资料").select_option(removed_asset["asset_id"])
    panel.get_by_role("button", name="确认重新纳入").click()
    expect(panel.get_by_role("status")).to_contain_text("已确认重新纳入")
    duplicate_reimport = next(
        row
        for row in client.get(cw + "/supplements").json()["data"]["items"]
        if row["title"] == "竞争重导"
    )
    ambiguous = removal_command(
        root + "/construction-runs",
        {
            "mode": "revision_only",
            "supplement_ids": [item["id"], duplicate_reimport["id"]],
            "model_selection": config,
        },
    )
    assert ambiguous.status_code == 409
    assert (
        client.get(cw + "/supplements/" + item["id"]).json()["data"]["inclusion_status"]
        == "pending"
    )

    queued = []

    def queue_competing_reimport():
        response = removal_command(
            root + "/construction-runs",
            {
                "mode": "revision_only",
                "supplement_ids": [duplicate_reimport["id"]],
                "model_selection": config,
            },
        )
        assert response.status_code == 202
        queued.append(response.json()["data"]["run"]["id"])

    publish_confirmed("低温观测", "重新分析：无组间差异", after_queue=queue_competing_reimport)
    head = client.get(root).json()["data"]["default_knowledge_version_id"]
    assert head != result
    (new_revision,) = client.get(material_list).json()["data"]["items"]
    assert new_revision["id"] == removed_asset["asset_id"]
    assert new_revision["asset_revision"] != removed_asset["asset_revision"]
    assert new_revision["analysis"]["important_summary"] == "重新分析：无组间差异"
    assert new_revision["document_refs"][0] != ref["document_asset_id"]
    new_url = root + "/files/" + new_revision["document_refs"][0] + "/download"
    assert client.get(new_url, params={"knowledge_version_id": head}).content == corrected
    assert client.get(new_url, params={"knowledge_version_id": version}).status_code == 409
    assert client.get(old_file, params={"knowledge_version_id": version}).content == raw
    assert client.get(old_file, params={"knowledge_version_id": head}).status_code == 409
    restored = client.get(root + "/evidence/" + ref["id"], params={"knowledge_version_id": version})
    assert restored.json()["data"]["excerpt"] == excerpt
    assert RunWorker(app.state.run_store, object()).run_once()
    stale = client.get(root + "/construction-runs/" + queued[0]).json()["data"]
    assert stale["status"] == "failed"
    assert client.get(root).json()["data"]["default_knowledge_version_id"] == head
    assert (
        removal_command(
            root + "/construction-runs",
            {
                "mode": "revision_only",
                "supplement_ids": [duplicate_reimport["id"]],
                "model_selection": config,
            },
        ).status_code
        == 409
    )
    panel.get_by_role("button", name="竞争重导", exact=True).click()
    expect(panel.get_by_text("已确认重新纳入：低温观测")).to_be_visible()
    panel.get_by_role("button", name="清除历史资料选择").click()
    expect(panel.get_by_role("button", name="确认资料", exact=True)).to_be_enabled()
    cleared = client.get(cw + "/supplements/" + duplicate_reimport["id"]).json()["data"]
    assert cleared["confirmation_status"] == "unconfirmed" and "confirmed_reimport" not in cleared

    # A deliberate title change selects the former asset explicitly from the removal history.
    revised_bytes = observation("Second observation, revised.")
    revised_format = (
        alternate_format
        if html_document or yaml_document
        else "md"
        if extension == "rst"
        else extension
    )
    upload("校订后的后续观测", revised_bytes, confirm=False, suffix=revised_format)
    panel.get_by_role("button", name="选择已移除资料").click()
    panel.get_by_label("历史资料").select_option(retained_asset["asset_id"])
    expect(panel.get_by_text("曾移除的资料：后续观测", exact=False)).to_be_visible()
    panel.get_by_role("button", name="确认重新纳入").click()
    expect(panel.get_by_role("status")).to_contain_text("已确认重新纳入")
    publish_confirmed("校订后的后续观测", "后续观测的修订分析")
    latest = client.get(material_list).json()["data"]
    assert {i["id"] for i in latest["items"]} == {
        removed_asset["asset_id"],
        retained_asset["asset_id"],
    }
    renamed = next(i for i in latest["items"] if i["id"] == retained_asset["asset_id"])
    assert renamed["title"] == "校订后的后续观测"
    assert renamed["content_format"] == revised_format
    assert renamed["asset_revision"] != retained_asset["asset_revision"]
    renamed_url = root + "/files/" + renamed["document_refs"][0] + "/download"
    assert (
        client.get(
            renamed_url, params={"knowledge_version_id": latest["knowledge_version_id"]}
        ).content
        == revised_bytes
    )
    assert (
        client.get(new_file, params={"knowledge_version_id": second_version}).content
        == second_bytes
    )
    assert not external_requests
