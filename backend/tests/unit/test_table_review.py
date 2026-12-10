"""Unverified candidates block publication; absence of a match is not certification."""

import copy
import hashlib

import pytest

from rpb.modules.knowledge.domain.table_review import (
    TableReviewRequired,
    require_no_unverified_tables,
    review_summary,
    table_candidates,
)


def material(text, identity="paper"):
    return {
        "text": text,
        "identity": {"asset_id": identity, "asset_revision": "asset-revision"},
        "object": {"id": "revision", "sha256": hashlib.sha256(text.encode()).hexdigest()},
    }


@pytest.mark.parametrize(
    "text",
    [
        "Table 6: Model results",
        "Table6: Model results",
        "TABLE A1. Model results",
        "Table IV Results",
        "表 2：实验结果",
        "intro\n Table 1.2: results\nend",
    ],
)
def test_detected_caption_remains_pending_and_preserves_exact_offsets(text):
    matches = table_candidates(text)
    assert len(matches) == 1 and text[matches[0]["start"] : matches[0]["end"]].strip()
    source = material(text)
    before = copy.deepcopy(source)
    with pytest.raises(TableReviewRequired) as error:
        require_no_unverified_tables([source])
    assert source == before
    report = error.value.table_structure_review
    assert report["assets"][0]["text_revision_id"] == "revision"
    assert report["assets"][0]["source_digest"] == source["object"]["sha256"]
    assert review_summary(report) == {
        "status": "pending",
        "affected_asset_count": 1,
        "candidate_count": 1,
    }
    assert text not in str(report)


@pytest.mark.parametrize(
    "text", ["Plain prose.", "See Table 6 for results.", "tabletop results", "Table tennis", ""]
)
def test_non_caption_text_does_not_invent_verified_structure(text):
    assert table_candidates(text) == []
    assert require_no_unverified_tables([material(text)]) is None
    assert review_summary(None) is None


def test_all_affected_assets_recorded_and_untrusted_verified_flag_cannot_bypass():
    sources = [
        material("Table 1: X\nTable 2: Y", "p1"),
        material("Plain text", "p2"),
        material("表3：Z", "p3"),
    ]
    sources[0]["table_structure_verified"] = True
    with pytest.raises(TableReviewRequired) as error:
        require_no_unverified_tables(sources)
    report = error.value.table_structure_review
    assert review_summary(report) == {
        "status": "pending",
        "affected_asset_count": 2,
        "candidate_count": 3,
    }
    assert [a["asset_id"] for a in report["assets"]] == ["p1", "p3"]
