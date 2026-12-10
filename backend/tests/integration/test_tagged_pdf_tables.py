from io import BytesIO

import pytest
from playwright.sync_api import expect
from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
)
from test_browser_business import browser_app as browser_app
from test_browser_runs import configured_browser
from test_construction_runs import setup
from test_incremental_vector_view import EmptyGraph
from test_ingestion_preview import FakePort
from test_material_analysis import confirmed_material, setup_txt
from test_mixed_publication_failure import accept_material
from test_paper_supplements import read
from test_pdf_material import material_pdf_file
from test_search_terms import subject as subject

from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.material_pdf import extract_pdf_material
from rpb.adapters.run_worker import RunWorker
from rpb.adapters.tagged_pdf_tables import resolve


def tagged_pdf(
    *, scope="Column", extra_glyphs=False, caption_text="Table 1: Calibration readings."
):
    writer = PdfWriter(clone_from=BytesIO(material_pdf_file("Original content.")))
    page = writer.pages[0]
    text = [
        ("Caption", caption_text),
        ("TH", "Condition"),
        ("TH", "Reading"),
        ("TD", "Cold"),
        ("TD", "42"),
    ]
    root = DictionaryObject({NameObject("/Type"): NameObject("/StructTreeRoot")})
    root_ref = writer._add_object(root)
    writer.root_object[NameObject("/StructTreeRoot")] = root_ref

    def element(kind, owner, key=None):
        props = {
            NameObject("/Type"): NameObject("/StructElem"),
            NameObject("/S"): NameObject("/" + kind),
            NameObject("/P"): owner,
            NameObject("/Pg"): page.indirect_reference,
        }
        if key is not None:
            props[NameObject("/K")] = NumberObject(key)
        result = DictionaryObject(props)
        return result, writer._add_object(result)

    table, table_ref = element("Table", root_ref)
    root[NameObject("/K")] = table_ref
    header, header_ref = element("TR", table_ref)
    data, data_ref = element("TR", table_ref)
    caption = element("Caption", table_ref, 0)[1]
    table[NameObject("/K")] = ArrayObject([caption, header_ref, data_ref])
    for indices, row, row_ref in ((range(1, 3), header, header_ref), (range(3, 5), data, data_ref)):
        children = ArrayObject()
        for index in indices:
            node, ref = element(text[index][0], row_ref, index)
            if row is header:
                node[NameObject("/A")] = DictionaryObject(
                    {
                        NameObject("/O"): NameObject("/Table"),
                        NameObject("/Scope"): NameObject("/" + scope),
                    }
                )
            children.append(ref)
        row[NameObject("/K")] = children
    positions = [(80, 720), (80, 680), (180, 680), (80, 652), (180, 652)]
    content = [
        f"/{kind} <</MCID {i}>> BDC BT /F1 12 Tf {x} {y} Td ({value}) Tj ET EMC"
        for i, ((kind, value), (x, y)) in enumerate(zip(text, positions, strict=True))
    ]
    if extra_glyphs:
        content.insert(3, "BT /F1 12 Tf 80 660 Td (Unbound table note) Tj ET")
    stream = DecodedStreamObject()
    stream.set_data("\n".join(content).encode())
    page.replace_contents(stream)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def test_tagged_pdf_explicit_cell_scopes_bind_to_canonical_text():
    raw = tagged_pdf()
    canonical = extract_pdf_material(raw)
    assert not canonical["reason"], canonical
    text = canonical["text"]
    manifest = resolve(
        raw,
        text,
        [
            {
                "page": s["page"],
                "start": s["start_offset"],
                "end": s["end_offset"],
            }
            for s in canonical["segments"]
        ],
        "native-tag-table-text",
    )
    assert manifest is not None, text
    (table,) = manifest.tables
    assert text[table.start : table.end] == text.rstrip()
    assert [text[r.start : r.end] for r in table.regions if r.kind == "cell"] == [
        "Condition",
        "Reading",
        "Cold",
        "42",
    ]
    assert [h.column_start for h in table.grid.headers] == [0, 1]


def test_tagged_pdf_unbound_text_or_header_scope_remains_pending():
    for raw in (tagged_pdf(scope="Row"), tagged_pdf(extra_glyphs=True)):
        canonical = extract_pdf_material(raw)
        assert not canonical["reason"], canonical
        text = canonical["text"]
        assert resolve(raw, text, [{"page": 1, "start": 0, "end": len(text)}], "unsafe") is None


@pytest.mark.parametrize("scope", ["Column", "Row"])
def test_tagged_pdf_can_publish_through_the_regular_material_run(subject, tmp_path, scope):
    c, h, root, app, engine, _ = subject
    request, _ = setup(subject)
    store = app.state.run_store

    def embedding(permit):
        assert scope == "Column", "unverified table may not dispatch embeddings"
        return FakePort(permit)

    publisher = FirstPublicationWorker(store, tmp_path, embedding, EmptyGraph())
    url, _, _ = setup_txt(
        c,
        h,
        root,
        store,
        engine,
        request["model_selection"],
        extension="pdf",
        raw=tagged_pdf(scope=scope, caption_text="Calibration readings"),
    )
    accept_material(c, h, url)
    assert publisher.run_once()
    run = read(c, url)
    head = read(c, root)["default_knowledge_version_id"]
    if scope == "Column":
        assert run["status"] == "succeeded", run
        assert run["published_knowledge_version_id"] == head
    else:
        assert run["status"] == "failed", run
        assert run["steps"][0]["result_summary"]["table_structure_review"]["status"] == "pending"
        assert head is None


def test_existing_material_version_rebuilds_for_first_tagged_pdf(subject, tmp_path):
    c, h, root, app, engine, _ = subject
    request, _ = setup(subject)
    store = app.state.run_store
    app.state.research_store.files = ImmutableFileStore(tmp_path)
    publisher = FirstPublicationWorker(store, tmp_path, FakePort, EmptyGraph())
    model = request["model_selection"]
    old, _, _ = setup_txt(c, h, root, store, engine, model, title="Previous plain material")
    accept_material(c, h, old)
    assert publisher.run_once()
    previous = read(c, root)["default_knowledge_version_id"]
    old_assets = read(c, f"{root}/materials?knowledge_version_id={previous}")["items"]
    raw = tagged_pdf(caption_text="Calibration readings")
    new, _, _ = setup_txt(
        c,
        h,
        root,
        store,
        engine,
        model,
        extension="pdf",
        raw=raw,
        classify_topic=False,
        title="New tagged table",
        graph_mode="rebuild",
    )
    assert read(c, new)["input_snapshot"]["graph_mode"] == "rebuild"
    accept_material(c, h, new)
    assert publisher.run_once()
    closed = read(c, new)
    assert closed["status"] == "succeeded", closed["steps"]
    head = read(c, root)["default_knowledge_version_id"]
    assert head == closed["published_knowledge_version_id"] != previous
    assert read(c, f"{root}/materials?knowledge_version_id={previous}")["items"] == old_assets
    assets = {
        row["title"]: row
        for row in read(c, f"{root}/materials?knowledge_version_id={head}")["items"]
    }
    assert set(assets) == {"Previous plain material", "New tagged table"}
    assert assets["Previous plain material"]["asset_revision"] == old_assets[0]["asset_revision"]


def test_browser_rebuild_option_publishes_existing_base_with_tagged_pdf(
    request, monkeypatch, tmp_path
):
    page, panel, app, c, h, root = configured_browser(monkeypatch, request)
    engine = request.getfixturevalue("browser_app")[2]
    store = app.state.run_store
    model = read(c, "/api/v1/me/model-selection")["selection"]
    publisher = FirstPublicationWorker(store, tmp_path, FakePort, EmptyGraph())
    baseline, _, _ = setup_txt(c, h, root, store, engine, model, title="Existing source")
    accept_material(c, h, baseline)
    assert publisher.run_once()
    previous = read(c, root)["default_knowledge_version_id"]
    confirmed_material(
        c,
        h,
        root,
        engine,
        extension="pdf",
        raw=tagged_pdf(),
        title="New table source",
        classify_topic=False,
    )
    panel.get_by_role("button", name="加载可选资料", exact=True).click()
    panel.get_by_label("New table source", exact=True).check()
    panel.get_by_label("按当前规则重建已有知识并纳入本次补充", exact=True).check()
    panel.get_by_role("button", name="启动资料构建", exact=True).click()
    expect(panel.get_by_role("heading", name="排队中", exact=True)).to_be_visible()
    (run,) = [r for r in read(c, root + "/construction-runs")["items"] if r["status"] == "queued"]
    url = root + "/construction-runs/" + run["id"]
    assert RunWorker(store, object()).run_once()
    assert read(c, url)["input_snapshot"]["graph_mode"] == "rebuild"
    panel.get_by_role("button", name="刷新本次结果", exact=True).click()
    panel.get_by_role("button", name="确认处理结果", exact=True).click()
    panel.get_by_label("重要信息摘要", exact=True).fill("人工核对校准资料")
    panel.get_by_label("项目相关性要点（每行一条）", exact=True).fill("用于校准对照")
    panel.get_by_role("button", name="保存资料分析", exact=True).click()
    expect(panel.get_by_text("已人工修改", exact=True)).to_be_visible()
    panel.get_by_role("button", name="确认有效分析（失败项不纳入）", exact=True).click()
    expect(panel.get_by_role("heading", name="重建范围待确认", exact=True)).to_be_visible()
    panel.get_by_role("button", name="确认按当前配置核验并构建版本", exact=True).click()
    expect(panel.get_by_role("heading", name="正在构建知识版本", exact=True)).to_be_visible()
    assert publisher.run_once()
    assert read(c, url)["status"] == "succeeded"
    assert read(c, root)["default_knowledge_version_id"] != previous
    page.close()
