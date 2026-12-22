import json
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from rpb.adapters import review_generation as g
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
    assert body == "拟合估计 [1 p1]\n\n观测均值 [1 p2]\n\n同一拟合 [1 p1]"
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


@pytest.mark.parametrize(
    ("text", "labels"), [("声明 [4]", []), ("声明 [4 p1]", []), ("声明", ["P9"])]
)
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


@pytest.mark.parametrize(
    "prompt",
    [
        g.OUTLINE,
        g.OUTLINE_ASSESS,
        g.CHAPTER,
        g.CHAPTER_ASSESS,
        g.CHAPTER_REVIEW,
        g.FINAL_METADATA,
        g.FINAL_REVIEW,
    ],
)
def test_writing_and_assessment_requests_keep_claims_within_the_evidence(prompt):
    assert prompt in g.JSON_PROMPTS
    for boundary in (
        "outline sets the questions and sequence only",
        "metric, comparator and conditions",
        "Anchor status claims to the time of the report or observation",
        "measurement mode explicitly identified in its supporting passage",
    ):
        assert boundary in prompt


def test_chapter_example_is_valid_json_with_traceable_passages():
    # Parse the worked example with the same contract as a genuine provider proposal.
    example = g.CHAPTER.split("Good response for a Chinese brief:\n", 1)[1]
    proposal, _ = json.JSONDecoder().raw_decode(example)
    chapter = ChapterDraft.model_validate(proposal)
    assert [part.passages for part in chapter.paragraphs] == [["P1"], ["P2", "P3"]]


def test_interleaved_assets_share_paper_numbers_and_reuse_registered_locations():
    first, second = item("A. B."), item("C.")
    second["evidence"].update(id="different-origin", asset_id="other-paper")
    passages = label_passages([first, second], {})
    passages["alias"] = passages["P1"]
    body, locations = render_chapter(
        draft(("A then C", ["P1", "alias", "P3"]), ("B then C", ["P2", "P3"])), passages
    )
    assert body == "A then C [1 p1][2 p1]\n\nB then C [1 p2][2 p1]"
    assert [item["excerpt"] for item in locations] == ["A.", "C.", "B."]
    assert len({item["evidence"]["id"] for item in locations}) == 3


def test_manual_chapter_citations_respect_revision_format_and_literal_markdown():
    from copy import deepcopy

    from rpb.adapters.review_protection import check_edited_markers

    refs = [dict(id="old", asset_id="paper"), dict(id="other", asset_id="paper")]
    text = "旧 [2]；新 [1 p2]；无登记 [2 p1]。 `[8 p9]` [7 p1](https://example.com)"
    legacy = dict(content={"content": text}, evidence=refs, revision="r", knowledge_version_id="v")
    current = dict(deepcopy(legacy), citation_format="paper_passage")
    for chapter, unexpected in [(legacy, ["[1 p2]", "[2 p1]"]), (current, ["[2]", "[2 p1]"])]:
        check_edited_markers(chapter)
        assert [issue["description"] for issue in chapter["citation_issues"]] == [
            f"引用标记 {marker} 缺少已登记的证据。" for marker in unexpected
        ]
        assert chapter["content"]["content"] == text and chapter["evidence"] == refs


def test_citation_positions_ignore_markdown_links_destinations_code_and_definitions():
    from rpb.adapters.review_citations import citation_layout

    text = (
        "> 引用 [1 p1][1 p2]，\n> 另见 [标题 [1 p1]](</a/[1 p1]>)。\r\n"
        "[描述](url#x[1 p1]) 及 [1 p3][source]、[参见][4 p4]，代码 `[8 p1]`。\n\n"
        "[4 p4]: /url\n[source]: /page\n\n末段 [5 p1]"
    )
    tokens, close = citation_layout(text)
    assert close == ""
    assert [label for _, _, label in tokens] == ["1 p1", "1 p2", "5 p1"]
    assert all(text[start:end] == f"[{label}]" for start, end, label in tokens)


def test_critic_gets_only_current_coverage_questions_separate_from_claims():
    brief = dict(topic="测量", scope="实验", requirements="报告不确定度")
    plan = dict(title="设备甲", type="method", key_points=["甲是否达到设计值？"])
    writing = dict(
        **brief,
        confirmed_outline={"chapters": [plan, {"title": "设备乙", "key_points": ["乙的未证推测"]}]},
        assigned_chapter=plan,
    )
    proposal = draft(("甲报告的是设计值", ["P2", "P1"]), ("另有疑问", []))
    audit = g.assessment_context(writing, proposal)
    assert audit["brief"] == brief
    assert audit["chapter_title"] == "设备甲"
    assert audit["chapter"] == proposal.model_dump()
    assert audit["coverage_questions"] == ["甲是否达到设计值？"]
    assert "达到设计值" not in str(audit["chapter"])
    assert "设备乙" not in str(audit)
    assert writing["confirmed_outline"]["chapters"][1]["title"] == "设备乙"


def test_review_distinguishes_capability_from_measurement_and_preserves_uncertainty():
    for prompt in (g.OUTLINE, g.OUTLINE_ASSESS, g.CHAPTER_ASSESS, g.CHAPTER_REVIEW, g.FINAL_REVIEW):
        assert "not an achieved value" in prompt
        assert "Different estimates alone" in prompt
        assert "uncertainty" in prompt
    for prompt in (g.CHAPTER_ASSESS, g.CHAPTER_REVIEW, g.FINAL_REVIEW):
        assert "不列已通过项" in prompt
    assert "coverage_questions" in g.CHAPTER_ASSESS
    assert "only the body" in g.FINAL_METADATA
