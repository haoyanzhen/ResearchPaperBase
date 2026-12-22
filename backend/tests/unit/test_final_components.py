import pytest

from rpb.adapters.review_final import final_view, replace_final_components


def test_only_selected_sections_change():
    manuscript = (
        "# 综述\r\n\r\n## 摘要\r\n\r\n旧摘要\r\n\r\n## 关键词\r\n词\r\n"
        "## 正文\r\n~~~\r\n## 摘要\r\n~~~\r\n原文 [1]\r\n"
        "## 参考文献\r\n旧书目\r\n## 人工附记\r\n保留！"
    )
    for selection, expected in [
        ({"abstract": "新摘要"}, manuscript.replace("旧摘要", "新摘要")),
        ({"references": "新书目"}, manuscript.replace("旧书目", "新书目")),
        (
            {"abstract": "A", "references": "B"},
            manuscript.replace("旧摘要", "A").replace("旧书目", "B"),
        ),
    ]:
        assert replace_final_components(manuscript, selection) == expected


@pytest.mark.parametrize("text", ["## 正文\n原稿", "## 摘要\n甲\n## 摘要\n乙"])
def test_unidentifiable_target_preserves_manuscript(text):
    with pytest.raises(ValueError):
        replace_final_components(text, {"abstract": "新摘要"})


def test_setext_boundary_and_html_literal():
    text = "## 摘要\n旧\n\n人工编辑的正文标题\n----------\n正文\n\n<pre>\n## 摘要\n</pre>"
    assert replace_final_components(text, {"abstract": "新"}) == text.replace("旧", "新")


def test_setext_component_projection_matches_saved_manuscript():
    text = "# 标题\n\n摘要\n----\n旧\n\n## 关键词\n词一、词二\n\n## 正文\n保留"
    saved = replace_final_components(text, {"abstract": "新"})
    view = final_view({"content": {"content": saved}})
    assert view["abstract"] == "新"
    assert view["keywords"] == ["词一", "词二"]


@pytest.mark.parametrize(
    ("body", "rows", "problems"),
    [
        ("[1] 与 [2]", "- [1][2] 论文甲", []),
        ("[2]", "- [1] 论文甲", ["缺少可配对"]),
        ("[1]", "- [1] 论文乙", ["无法唯一配对"]),
        ("[1]", "- [1] 论文甲\n- [1] 论文乙", ["无法唯一配对"]),
        ("[1]", "~~~\n- [1] 论文甲\n~~~", ["缺少可配对"]),
        ("[1]", "示例 `跨行\n[1] 论文甲\n结束`", ["缺少可配对"]),
        ("代码 `[3]` 与 [4]", "- [1] 论文甲", ["缺少已登记"]),
    ],
)
def test_final_bibliography_pairing(body, rows, problems):
    from rpb.adapters.review_final import final_citation_advice

    issues = final_citation_advice(body + "\n\n## 参考文献\n" + rows, [{}, {}], "- [1][2] 论文甲")
    assert len(issues) == len(problems)
    assert all(
        problem in issue["description"] for issue, problem in zip(issues, problems, strict=True)
    )


def test_reference_regeneration_keeps_original_numbers_and_pairing_catalog():
    from rpb.adapters.review_final import (
        bibliography,
        final_citation_advice,
        manuscript_citation_numbers,
    )

    refs = [
        {"asset_id": "a", "asset_kind": "paper", "knowledge_version_id": "v1"},
        {"asset_id": "b", "asset_kind": "paper", "knowledge_version_id": "v2"},
    ]
    records = {("v1", "paper", "a"): ("论文甲", None), ("v2", "paper", "b"): ("论文乙", None)}
    catalog = bibliography(refs, records)
    text = "## 正文\n只留 [2]\n\n## 参考文献\n" + catalog
    filtered = bibliography(refs, records, manuscript_citation_numbers(text))
    assert filtered == "- [2] 论文乙"
    saved = replace_final_components(text, {"references": filtered})
    assert final_citation_advice(saved, refs, catalog) == []
    restored = saved.replace("只留 [2]", "恢复 [1]、[2]").replace(filtered, catalog)
    assert final_citation_advice(restored, refs, catalog) == []


def test_body_heading_named_abstract_is_not_leading_manuscript_metadata():
    with pytest.raises(ValueError):
        replace_final_components("## 第一章\n正文\n## 摘要\n附记", {"abstract": "新"})


@pytest.mark.parametrize(
    ("expected", "modified"),
    [
        ("Comparing `alpha` estimators", "Comparing `beta` estimators"),
        ("[Source](https://example.org/a)", "[Source](https://example.org/b)"),
    ],
)
def test_distinct_inline_bibliographic_identities_do_not_collapse(expected, modified):
    from rpb.adapters.review_final import final_citation_advice

    original = "- [1] " + expected
    assert not final_citation_advice("证据 [1]\n\n## 参考文献\n" + original, [{}], original)
    issues = final_citation_advice("证据 [1]\n\n## 参考文献\n- [1] " + modified, [{}], original)
    assert len(issues) == 1 and "无法唯一配对" in issues[0]["description"]


def test_mixed_chapter_assembly_numbers_project_assets_in_order_of_first_use():
    from rpb.adapters.review_final import (
        assemble_body,
        bibliography,
        final_citation_advice,
        manuscript_citation_numbers,
    )

    old = {"id": "old", "asset_id": "A", "asset_kind": "paper", "knowledge_version_id": "v1"}
    newer = dict(old, id="new", knowledge_version_id="v2")
    other = dict(old, id="other", asset_id="B")
    chapters = [
        {"title": "旧章", "content": {"content": "[2]、[1]"}, "evidence": [old, other]},
        {
            "title": "新章",
            "content": {"content": "[1 p1]、[1 p2]、[7 p1]"},
            "evidence": [newer, old],
            "citation_format": "paper_passage",
        },
    ]
    body, refs, problems = assemble_body(chapters)
    assert body == "## 旧章\n\n[1 p1]、[2 p1]\n\n## 新章\n\n[2 p2]、[2 p1]、[7 p1]"
    assert refs == [other, old, newer]
    assert len(problems) == 1 and "[7 p1]" in problems[0]["description"]
    publications = {
        ("v1", "paper", "B"): ("同名", None),
        ("v1", "paper", "A"): ("同名", None),
        ("v2", "paper", "A"): ("更新名称", None),
    }
    catalog = bibliography(refs, publications, paper_passages=True)
    assert catalog == "- [1] 同名\n- [2] 同名"
    markdown = "## 正文\n[2 p2] [2 p9]\n\n## 参考文献\n" + catalog
    used = manuscript_citation_numbers(markdown, valid_labels={"1 p1", "2 p1", "2 p2"})
    assert bibliography(refs, publications, used, paper_passages=True) == "- [2] 同名"
    issues = final_citation_advice(markdown, refs, catalog, paper_passages=True)
    assert len(issues) == 1 and "[2 p9]" in issues[0]["description"]


def test_completion_tracks_utf16_occurrences_and_keeps_literal_markdown():
    from rpb.adapters.review_final import completed_markdown

    refs = [
        {"id": "a", "asset_id": "A"},
        {"id": "b", "asset_id": "B"},
        {"id": "a-new", "asset_id": "A"},
    ]
    literals = (
        "\n\n    [1 p1]\n\n`[1 p1]` \\[2 p1] [1 p1](https://example.org) [9 p7]\n~~~\n[1 p1]\n~~~"
    )
    bibliography = "- [1] A\n- [2] B"
    text = "🪐 [1 p1][2 p1] [1 p2]。再引 [1 p2]" + literals + "\n\n## 参考文献\n" + bibliography
    final = {"citation_format": "paper_passage", "content": {"content": text}, "references": refs}
    out, issues, occurrences = completed_markdown(final, bibliography)
    assert out == "🪐 [1][2]。再引 [1]" + literals + "\n\n## 参考文献\n" + bibliography
    assert not issues
    assert [occ["evidence_ids"] for occ in occurrences] == [["a", "a-new"], ["b"], ["a-new"]]
    assert occurrences[0]["start"] == 3
    encoded = out.encode("utf-16-le")
    assert [encoded[2 * o["start"] : 2 * o["end"]].decode("utf-16-le") for o in occurrences] == [
        "[1]",
        "[2]",
        "[1]",
    ]


def test_legacy_completion_preserves_unverifiable_bibliography_and_human_text():
    from rpb.adapters.review_final import completed_markdown

    refs = [
        {"id": "a", "asset_id": "A"},
        {"id": "a2", "asset_id": "A"},
        {"id": "b", "asset_id": "B"},
    ]
    original = "- [1][2] Alpha\n- [3] Beta"
    saved = "- [1][2] Alpha\n- [3] Beta（人工增补）\n- [88] 外部资料"
    body = "旧稿 [1] [2]、[3]；[99]。"
    final = {"content": {"content": body + "\n\n## 参考文献\n" + saved}, "references": refs}
    out, issues, occurrences = completed_markdown(final, original)
    assert out == "旧稿 [1]、[2]；[99]。\n\n## 参考文献\n" + saved.replace("[1][2]", "[1]")
    assert [i["evidence_ids"] for i in occurrences] == [["a", "a2"], ["b"]]
    assert [i["description"].split()[1] for i in issues] == ["[3]", "[88]"]


def test_paper_and_material_can_share_asset_uuid_without_sharing_a_bibliography_entry():
    from rpb.adapters.review_final import bibliography

    paper = {"id": "p", "asset_kind": "paper", "asset_id": "A", "knowledge_version_id": "v"}
    material = dict(paper, id="m", asset_kind="material")
    records = {("v", "paper", "A"): ("论文", None), ("v", "material", "A"): ("资料", None)}
    assert bibliography([paper, material], records, paper_passages=True) == "- [1] 论文\n- [2] 资料"


def test_completion_collapses_intact_legacy_catalog_rows_from_different_versions():
    from rpb.adapters.review_final import completed_markdown

    refs = [{"id": "v1", "asset_id": "A"}, {"id": "v2", "asset_id": "A"}]
    original = "- [1] 原题\n- [2] 旧书目的另一版本"
    final = {
        "content": {"content": "混版 [1][2]。\n\n## 参考文献\n" + original},
        "references": refs,
    }
    out, problems, occurrences = completed_markdown(final, original)
    assert out == "混版 [1]。\n\n## 参考文献\n- [1] 原题\n"
    assert not problems and occurrences[0]["evidence_ids"] == ["v1", "v2"]
