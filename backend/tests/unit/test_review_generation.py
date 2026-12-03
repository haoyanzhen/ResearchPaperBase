from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from rpb.adapters.review_generation import (
    ChapterDraft,
    Outline,
    OutlineAssessment,
    finish_outline,
    label_passages,
    render_chapter,
)


def item(text="Peak was 38 times.\nThe fit predicted 68 times.", start=10):
    return {
        "evidence": {
            "id": "parent",
            "asset_id": "paper",
            "knowledge_version_id": "frozen",
            "project_id": "project",
            "target": {"text_revision_id": "revision"},
            "locator": {
                "kind": "text_range",
                "start_offset": start,
                "end_offset": start + len(text),
            },
        },
        "excerpt": text,
    }


def draft(*paragraphs):
    return ChapterDraft.model_validate(
        {"paragraphs": [{"text": text, "passages": labels} for text, labels in paragraphs]}
    )


def test_passage_numbers_follow_citation_order_and_pin_original_page_offsets():
    source = item()
    text = source["excerpt"]
    doc = SimpleNamespace(text="a" * 10 + text, page_ranges=[(0, 29), (29, 10 + len(text))])
    passages = label_passages([source], {"revision": doc})
    assert list(passages) == ["P1", "P2"]
    body, refs = render_chapter(
        draft(("拟合估计", ["P2"]), ("观测均值", ["P1"]), ("同一拟合", ["P2"])), passages
    )
    assert body == "拟合估计 [1]\n\n观测均值 [2]\n\n同一拟合 [1]"
    assert [r["excerpt"] for r in refs] == ["The fit predicted 68 times.", "Peak was 38 times."]
    for ref in refs:
        ptr = ref["evidence"]
        assert ptr["knowledge_version_id"] == "frozen"
        assert ptr["target"]["text_revision_id"] == "revision"
        loc = ptr["locator"]
        assert doc.text[loc["start_offset"] : loc["end_offset"]] == ref["excerpt"]


def test_table_citations_cannot_reach_inter_cell_text():
    source = {
        **item("A 14 GAP 79 Z"),
        "citation_structure": "table",
        "citation_cell_ranges": [(2, 4), (9, 11)],
    }
    passages = label_passages([source], {})
    assert [p.text for p in passages.values()] == ["14", "79"]
    assert [(p.start, p.end) for p in passages.values()] == [(2, 4), (9, 11)]


def test_repeated_quotes_resolve_to_the_labelled_occurrence():
    passages = label_passages([item("Repeat. Repeat.")], {})
    _, refs = render_chapter(draft(("第二处", ["P2"])), passages)
    assert refs[0]["evidence"]["locator"]["start_offset"] == 18


@pytest.mark.parametrize(("text", "labels"), [("声明 [4]", []), ("声明", ["P9"])])
def test_model_cannot_invent_visible_or_registered_evidence(text, labels):
    with pytest.raises(ValueError):
        render_chapter(draft((text, labels)), {})


def test_no_sources_allows_an_explicitly_unreferenced_draft():
    body, refs = render_chapter(draft(("可进一步观测。", [])), {})
    assert "本次生成没有可用的项目证据" in body
    assert refs == []


def test_pinned_text_mismatch_rejected_before_citing():
    with pytest.raises(ValueError):
        label_passages([item()], {"revision": SimpleNamespace(text="x" * 100, page_ranges=[])})


def test_outline_support_preserves_writing_plan_and_flags_empty_version():
    outline = Outline.model_validate(
        {
            "expanded_brief": {"topic": "光变测量", "scope": "光学波段", "background": "时序测光"},
            "title": "光变",
            "abstract_prompt": "范围和背景",
            "chapters": [
                {"title": "测光", "required": True, "type": "方法", "key_points": ["测光误差"]}
            ],
        }
    )
    assessment = OutlineAssessment.model_validate(
        {
            "chapters": [
                {
                    "support_summary": "测光证据有限",
                    "low_support": False,
                    "suggestion": "补入观测记录",
                }
            ],
            "issues": [{"description": "范围稍广", "suggestion": "限定观测波段"}],
        }
    )
    proposal = finish_outline(outline, assessment, False)
    assert proposal["chapters"][0]["risk_codes"] == ["low_support_0"]
    assert "补入观测记录" in proposal["chapters"][0]["support_summary"]
    assert proposal["review_issues"][0]["description"] == "范围稍广"
    with pytest.raises(ValueError):
        finish_outline(outline, OutlineAssessment(chapters=[], issues=[]), True)


def test_missing_explicit_required_value_or_foreign_id_is_not_a_valid_outline():
    with pytest.raises(ValidationError):
        Outline.model_validate(
            {
                "expanded_brief": {"topic": "T", "scope": "S", "background": "B"},
                "title": "X",
                "abstract_prompt": "Y",
                "chapters": [
                    {"id": "client-chosen", "title": "Z", "type": "summary", "key_points": ["P"]}
                ],
            }
        )


def test_chapter_omission_requires_explicit_in_package_passage():
    from rpb.adapters.review_generation import ChapterAssessment

    source = item()
    source["evidence"]["asset_kind"] = "paper"
    passages = label_passages([source], {})
    advice = {"description": "Discussion misses this result", "suggestion": "Compare the result"}
    assessment = ChapterAssessment(issues=[advice, dict(advice, omitted_passages=["P2", "P1"])])
    (generic, grounded), locations = assessment.grounded_issues(passages)
    assert generic == advice
    assert grounded["omitted_evidence"] == [p["evidence"] for p in locations]
    assert locations == [passages["P2"].citation(), passages["P1"].citation()]
    with pytest.raises(ValueError, match="Unknown omission passage"):
        ChapterAssessment(issues=[dict(advice, omitted_passages=["outside"])]).grounded_issues(
            passages
        )


def test_outline_support_uses_only_selected_registered_passage_locations():
    from rpb.adapters.review_generation import outline_support_locations

    passages = label_passages([item("First. Second.")], {})

    def assessment(labels):
        return OutlineAssessment(
            chapters=[
                {
                    "support_summary": "支撑",
                    "suggestion": "",
                    "low_support": False,
                    "support_passages": labels,
                },
                {"support_summary": "待补", "suggestion": "补原文", "low_support": True},
            ],
            issues=[],
        )

    ids, locations = outline_support_locations(assessment(["P2", "P2"]), passages)
    assert locations == [passages["P2"].citation()]
    assert ids == [[locations[0]["evidence"]["id"]], []]
    with pytest.raises(ValueError, match="Unknown outline support"):
        outline_support_locations(assessment(["outside"]), passages)
