import pytest

from rpb.adapters.research_scientific_review import (
    canonical_draft,
    citation_issues,
    locate_quote,
    resolve_anchor,
)


@pytest.mark.parametrize("gap", [" ", "   ", "\t", "\n", "\r\n", "\r", "\r\n  \t"])
def test_wrapped_words_map_to_original_character_offsets(gap):
    excerpt = f"🌌：星场{gap}定位。"
    assert locate_quote(excerpt, "星场 定位") == (2, 6 + len(gap))
    item = {"evidence": {"id": "P1"}, "excerpt": excerpt}
    draft = "方法适用于星场定位。 [P1] «星场 定位»"
    assert not citation_issues(draft, [item])
    assert canonical_draft(draft, [item]) == f"方法适用于星场定位。 [P1] «星场{gap}定位»"


@pytest.mark.parametrize(
    "excerpt,quote",
    [
        ("A B and A\nB", "A B"),
        ("aaaa", "aaa"),
        ("A\n \t\nB", "A B"),
        ("A\r\n\r\nB", "A B"),
        ("A\fB", "A B"),
        ("hetero-\nscedastic", "heteroscedastic"),
        ("claude-1.3", "claude 1.3"),
        ("Only if", "only if"),
        ("A B", "A\n\nB"),
    ],
)
def test_ambiguous_or_changed_quotation_has_no_position(excerpt, quote):
    assert locate_quote(excerpt, quote) is None


def test_context_selects_correct_occurrence():
    text = "A B before. Then A\nB after."
    assert locate_quote(text, "Then A B") == (12, 20)


def test_table_quote_requires_containment_in_one_verified_cell():
    item = {
        "excerpt": "Sirius A  1.46\nVega  0.03",
        "citation_structure": "table",
        "citation_cell_ranges": [(0, 8), (10, 14), (15, 19), (21, 25)],
    }
    assert resolve_anchor(item, "Sirius A") == (0, 8)
    assert resolve_anchor(item, "Sirius A  1.46") is None
    assert resolve_anchor(item, "1.46\nVega") is None
    assert resolve_anchor(item, "1.46 Vega") is None
    del item["citation_cell_ranges"]
    assert resolve_anchor(item, "Sirius A") is None
