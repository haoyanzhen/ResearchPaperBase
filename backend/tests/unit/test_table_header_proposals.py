import copy
import json
from pathlib import Path

import pytest

from rpb.modules.knowledge.domain.layout_mapping import map_grid
from rpb.modules.knowledge.domain.table_header_proposals import propose_header_scopes


def test_model_numeric_headers_apply_to_data_not_their_own_text():
    rows = [["Model", "Index 0", "Index 4"], ["", "", ""], ["A", "50%", "60%"], ["B", "40%", "55%"]]
    text = "Model Index 0 Index 4\nA 50% 60%\nB 40% 55%"
    result = propose_header_scopes(rows, map_grid(text, rows, start=0, end=len(text)))
    assert result["status"] == "matched_layout_grammar" and result["publication_allowed"] is False
    assert result["data_source_rows"] == [2, 3]
    scope = next(x for x in result["scopes"] if x["source_row"] == 0 and x["source_column"] == 1)
    assert (scope["row_start"], scope["row_end"], scope["column_start"], scope["column_end"]) == (
        0,
        2,
        1,
        2,
    )
    assert text[scope["start"] : scope["end"]] == "Index 0"


def p4():
    return json.loads(
        (Path(__file__).parents[1] / "fixtures/table-header-layout-p4.json").read_text()
    )


def test_real_p4_automatic_scopes_match_atomic_source_fixture():
    source = p4()
    result = propose_header_scopes(source["rows"], source["mapping"], source["placements"])
    gold = json.loads((Path(__file__).parents[1] / "fixtures/table-headers-p4.json").read_text())
    assert source["source_digest"] == gold["canonical_document_sha256"]
    regions = {x["id"]: x for x in gold["table"]["regions"]}
    expected = {
        (
            regions[h["header_id"]]["start"] + gold["document_start"],
            regions[h["header_id"]]["end"] + gold["document_start"],
            h["row_start"],
            h["row_end"],
            h["column_start"],
            h["column_end"],
        )
        for h in gold["table"]["grid"]["headers"]
    }
    actual = {
        (x["start"], x["end"], x["row_start"], x["row_end"], x["column_start"], x["column_end"])
        for x in result["scopes"]
    }
    assert actual == expected and len(actual) == 63
    assert result["publication_allowed"] is False
    assert source == p4(), "source layout must not change"


@pytest.mark.parametrize(
    "defect", ["span", "unknown_value", "ragged", "group_label", "header_prompt", "unmapped"]
)
def test_unknown_or_inconsistent_layout_does_not_acquire_scopes(defect):
    source = copy.deepcopy(p4())
    if defect == "span":
        next(x for x in source["placements"] if x["row"] == 1 and x["column"] == 0)["row_span"] = 5
    elif defect == "unknown_value":
        source["rows"][1][2] = "value not known"
    elif defect == "ragged":
        source["rows"][2].pop()
    elif defect == "group_label":
        source["rows"][2][0] = "second conflicting label"
    elif defect == "header_prompt":
        source["rows"][7][1] = "unknown"
    else:
        source["mapping"]["status"] = "unmapped"
    result = propose_header_scopes(source["rows"], source["mapping"], source["placements"])
    assert result["status"] == "unresolved" and result["scopes"] == []
    assert result["publication_allowed"] is False


def test_missing_exact_header_source_fails_instead_of_inventing_offset():
    source = p4()
    source["mapping"]["cells"] = [
        c for c in source["mapping"]["cells"] if not (c["row"] == 0 and c["column"] == 2)
    ]
    with pytest.raises(ValueError, match="no exact source"):
        propose_header_scopes(source["rows"], source["mapping"], source["placements"])
