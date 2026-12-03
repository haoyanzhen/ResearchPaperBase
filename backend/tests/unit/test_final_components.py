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
        {"asset_id": "a", "knowledge_version_id": "v1"},
        {"asset_id": "b", "knowledge_version_id": "v2"},
    ]
    records = {("v1", "a"): ("论文甲", None), ("v2", "b"): ("论文乙", None)}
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
