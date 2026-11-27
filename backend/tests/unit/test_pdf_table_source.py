import hashlib
import sys
from types import SimpleNamespace

import pytest

from rpb.adapters.pdf_table_source import inspect_pdf_tables, ruled_regions


def fixture(monkeypatch, *, count=1, empty=False):
    import rpb.adapters.pdf_table_source as adapter
    monkeypatch.setattr(adapter, "internal_note_links", lambda raw: [])
    monkeypatch.setattr(adapter, "caption_inventory", lambda *args: [])
    monkeypatch.setattr(adapter, "ruling_tail_warnings", lambda *args: [])
    class Table:
        bbox = (0, 0, 50, 50)
        rows = [SimpleNamespace(cells=[(0, 0, 25, 25), (25, 0, 50, 25)])]

        def extract(self, **kwargs):
            return [["A", "1"]]

    class Page:
        bbox = (0, 0, 100, 100)
        edges = []

        def extract_text_lines(self):
            return []

        def find_tables(self, settings):
            return [] if empty else [Table()]

    class PDF:
        pages = [Page() for _ in range(count)]

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    monkeypatch.setitem(
        sys.modules, "pdfplumber", SimpleNamespace(open=lambda *a: PDF(), __version__="test")
    )
    raw = b"%PDF-fake"
    text = "Table 1: example\nA 1"
    return dict(
        raw=raw,
        text=text,
        pages=[dict(page=1, start=0, end=len(text))],
        text_revision="v1",
        expected_pdf_digest=hashlib.sha256(raw).hexdigest(),
        expected_text_digest=hashlib.sha256(text.encode()).hexdigest(),
    )


def test_mapped_layout_does_not_approve_boundary_or_publication(monkeypatch):
    args = fixture(monkeypatch)
    result = inspect_pdf_tables(**args)
    assert len(result["layout_candidates"]) == 1
    proposal = result["layout_candidates"][0]
    assert proposal["mapping"]["status"] == "mapped"
    assert proposal["status"] == "pending"
    assert proposal["cell_bboxes"] == [[(0, 0, 25, 25), (25, 0, 50, 25)]]
    assert result["publication_allowed"] is False
    assert result["pdf_digest"] == args["expected_pdf_digest"]
    assert result["text_digest"] == args["expected_text_digest"]
    assert result["text_revision"] == "v1"
    assert len(result["caption_candidates"]) == 1


@pytest.mark.parametrize(
    "defect", ["pdf_hash", "text_hash", "page_range", "page_count", "revision"]
)
def test_stale_or_incomplete_input_refuses_report(monkeypatch, defect):
    args = fixture(monkeypatch, count=2 if defect == "page_count" else 1)
    if defect == "pdf_hash":
        args["expected_pdf_digest"] = "bad"
    elif defect == "text_hash":
        args["expected_text_digest"] = "bad"
    elif defect == "page_range":
        args["pages"][0]["start"] = 5
    elif defect == "revision":
        args["text_revision"] = ""
    with pytest.raises(ValueError):
        inspect_pdf_tables(**args)


def test_no_geometry_does_not_discard_caption_candidate(monkeypatch):
    result = inspect_pdf_tables(**fixture(monkeypatch, empty=True))
    assert not result["layout_candidates"] and result["caption_candidates"]
    assert result["status"] == "pending" and result["publication_allowed"] is False


def test_zero_candidates_is_not_absence_proof(monkeypatch):
    args = fixture(monkeypatch, empty=True)
    args["text"] = "plain"
    args["pages"][0]["end"] = 5
    args["expected_text_digest"] = hashlib.sha256(b"plain").hexdigest()
    result = inspect_pdf_tables(**args)
    assert result["status"] == "no_candidate_not_verified"
    assert result["publication_allowed"] is False


def test_rule_groups_split_at_caption_and_do_not_merge_distinct_widths():
    page = SimpleNamespace(
        edges=[
            dict(orientation="h", width=200, x0=10, x1=210, top=y) for y in [10, 20, 30, 60, 70, 80]
        ],
        extract_text_lines=lambda: [dict(text="Table1: caption", top=40)],
    )
    assert ruled_regions(page) == [(10, 10, 210, 30), (10, 60, 210, 80)]


@pytest.mark.parametrize(
    "defect", ["page_type", "revision_type", "empty_pages", "trailing_content"]
)
def test_strict_binding_types_and_complete_page_coverage(monkeypatch, defect):
    args = fixture(monkeypatch)
    if defect == "page_type":
        args["pages"][0]["page"] = True
    elif defect == "revision_type":
        args["text_revision"] = 1
    elif defect == "empty_pages":
        args["pages"] = []
    else:
        args["pages"][0]["end"] -= 1
    with pytest.raises(ValueError):
        inspect_pdf_tables(**args)


@pytest.mark.parametrize("limit", ["per_trial", "grid_text", "total_text", "document_candidates"])
def test_layout_resource_limits_fail_instead_of_returning_partial_report(monkeypatch, limit):
    args = fixture(monkeypatch)
    pdf = sys.modules["pdfplumber"].open()
    page = pdf.pages[0]
    table = page.find_tables({})[0]
    if limit == "per_trial":
        page.find_tables = lambda settings: [table] * 201
    elif limit == "grid_text":
        table.extract = lambda **kwargs: [["x" * 200_001]]
        page.find_tables = lambda settings: [table]
    elif limit == "total_text":
        table.extract = lambda **kwargs: [["x" * 200_000]]
        page.find_tables = lambda settings: [table] * 11
    else:
        tables = [
            SimpleNamespace(bbox=(i, 0, i + 1, 1), rows=[], extract=lambda **k: [["x"]])
            for i in range(200)
        ]
        page.find_tables = lambda settings: tables
        pdf.pages = [page] * 11
        args["text"] = "x\n" * 11
        args["expected_text_digest"] = hashlib.sha256(args["text"].encode()).hexdigest()
        args["pages"] = [dict(page=i + 1, start=i * 2, end=i * 2 + 1) for i in range(11)]
    monkeypatch.setattr(sys.modules["pdfplumber"], "open", lambda *a: pdf)
    with pytest.raises(ValueError, match="limit exceeded"):
        inspect_pdf_tables(**args)


def test_parser_failure_is_not_reported_as_no_tables(monkeypatch):
    args = fixture(monkeypatch)

    def fail(*args):
        raise RuntimeError("parser failed")

    monkeypatch.setattr(sys.modules["pdfplumber"], "open", fail)
    with pytest.raises(RuntimeError):
        inspect_pdf_tables(**args)


def test_report_freezes_exact_canonical_page_ranges(monkeypatch):
    args = fixture(monkeypatch)
    result = inspect_pdf_tables(**args)
    expected = [{"page": 1, "start": 0, "end": len(args["text"])}]
    assert result["source_pages"] == expected
    args["pages"][0]["end"] = 1
    args["pages"].append({"page": 2, "start": 1, "end": 2})
    assert result["source_pages"] == expected


@pytest.mark.parametrize("limit", ["pdf_bytes", "canonical_text", "page_count", "pdf_magic"])
def test_input_safety_limits_reject_before_parser(monkeypatch, limit):
    args = fixture(monkeypatch)

    def unexpected(*a):
        pytest.fail("parser must not run after input limit failure")

    monkeypatch.setattr(sys.modules["pdfplumber"], "open", unexpected)
    if limit == "pdf_bytes":
        args["raw"] = b"%PDF-" + b"0" * 52_428_800
        args["expected_pdf_digest"] = hashlib.sha256(args["raw"]).hexdigest()
    elif limit == "canonical_text":
        args["text"] = "x" * 200_001
        args["expected_text_digest"] = hashlib.sha256(args["text"].encode()).hexdigest()
    elif limit == "page_count":
        args["text"] = "x" * 2001
        args["expected_text_digest"] = hashlib.sha256(args["text"].encode()).hexdigest()
        args["pages"] = [dict(page=i + 1, start=i, end=i + 1) for i in range(2001)]
    else:
        args["raw"] = b"invalid"
        args["expected_pdf_digest"] = hashlib.sha256(args["raw"]).hexdigest()
    with pytest.raises(ValueError):
        inspect_pdf_tables(**args)


def test_region_limit_rejects_before_crop(monkeypatch):
    import rpb.adapters.pdf_table_source as adapter

    args = fixture(monkeypatch)
    monkeypatch.setattr(adapter, "ruled_regions", lambda p: [(0, 0, 1, 1)] * 201)
    with pytest.raises(ValueError, match="region limit"):
        inspect_pdf_tables(**args)


def test_numeric_mapping_keeps_raw_layout_and_publication_blocked(monkeypatch):
    args = fixture(monkeypatch)
    pdf = sys.modules["pdfplumber"].open()
    table = pdf.pages[0].find_tables({})[0]
    original = [["group", "1\n2", "3\n4"]]
    table.extract = lambda **kwargs: original
    pdf.pages[0].find_tables = lambda settings: [table]
    monkeypatch.setattr(sys.modules["pdfplumber"], "open", lambda *a: pdf)
    args["text"] = "group 1 3\n2 4"
    args["pages"][0]["end"] = len(args["text"])
    args["expected_text_digest"] = hashlib.sha256(args["text"].encode()).hexdigest()
    result = inspect_pdf_tables(**args)
    proposal = result["layout_candidates"][0]
    assert proposal["numeric_row_proposal"]["mapping"]["status"] == "mapped"
    assert proposal["numeric_row_proposal"]["status"] == "pending"
    assert proposal["status"] == result["status"] == "pending"
    assert result["publication_allowed"] is False
    assert proposal["rows"] == original == [["group", "1\n2", "3\n4"]]
    assert proposal["bbox"] == [0, 0, 50, 50]
    assert proposal["cell_bboxes"] == [[(0, 0, 25, 25), (25, 0, 50, 25)]]


def test_numeric_limit_refuses_entire_adapter_report(monkeypatch):
    args = fixture(monkeypatch)
    pdf = sys.modules["pdfplumber"].open()
    valid = pdf.pages[0].find_tables({})[0]
    oversized = SimpleNamespace(
        bbox=(0, 0, 60, 60),
        rows=[],
        extract=lambda **kwargs: [["g", "1\n" * 33334, "2\n" * 33334]],
    )
    pdf.pages[0].find_tables = lambda settings: [valid, oversized]
    monkeypatch.setattr(sys.modules["pdfplumber"], "open", lambda *a: pdf)
    with pytest.raises(ValueError, match="numeric row proposal exceeds logical slot limit"):
        inspect_pdf_tables(**args)


def test_complete_rules_extend_columns_over_long_last_row():
    from rpb.adapters.pdf_table_source import complete_rule_settings

    region = SimpleNamespace(
        width=102,
        edges=[dict(orientation="h", width=100, x0=0, x1=100, top=y) for y in [10, 20, 80]],
    )
    short = SimpleNamespace(
        bbox=(2, 10, 98, 20),
        rows=[SimpleNamespace(cells=[(2, 10, 30, 20), (30, 10, 98, 20), None])],
    )
    settings = complete_rule_settings(region, [short], [10, 20, 80])
    assert settings == dict(
        vertical_strategy="explicit",
        explicit_vertical_lines=[0, 30, 100],
        horizontal_strategy="explicit",
        explicit_horizontal_lines=[10, 20, 80],
    )
    assert short.bbox == (2, 10, 98, 20)


def test_complete_rules_single_column_is_not_invented():
    from rpb.adapters.pdf_table_source import complete_rule_settings

    region = SimpleNamespace(
        width=100, edges=[dict(orientation="h", width=100, x0=0, x1=100, top=y) for y in [0, 10]]
    )
    table = SimpleNamespace(bbox=(1, 0, 99, 10), rows=[SimpleNamespace(cells=[(1, 0, 99, 10)])])
    assert complete_rule_settings(region, [table], [0, 10]) is None


def test_complete_rule_grid_limit_is_explicit_failure():
    from rpb.adapters.pdf_table_source import complete_rule_settings

    region = SimpleNamespace(
        width=100, edges=[dict(orientation="h", width=100, x0=0, x1=100, top=y) for y in [0, 10]]
    )
    table = SimpleNamespace(
        bbox=(0, 0, 100, 10), rows=[SimpleNamespace(cells=[(0, 0, 50, 10), (50, 0, 100, 10)])]
    )
    with pytest.raises(ValueError, match="complete rule grid slot limit"):
        complete_rule_settings(region, [table], list(range(50002)))


def test_adapter_keeps_short_and_complete_rule_alternatives(monkeypatch):
    import rpb.adapters.pdf_table_source as adapter

    args = fixture(monkeypatch)
    pdf = sys.modules["pdfplumber"].open()
    page = pdf.pages[0]
    page.width = 102
    page.edges = [dict(orientation="h", width=100, x0=0, x1=100, top=y) for y in [0, 10, 80]]
    page.crop = lambda box: page
    short = SimpleNamespace(
        bbox=(2, 0, 98, 10),
        rows=[SimpleNamespace(cells=[(2, 0, 30, 10), (30, 0, 98, 10)])],
        extract=lambda **kwargs: [["A", "1"]],
    )
    complete = SimpleNamespace(
        bbox=(0, 0, 100, 80),
        rows=[
            SimpleNamespace(cells=[(0, 0, 30, 10), (30, 0, 100, 10)]),
            SimpleNamespace(cells=[(0, 10, 30, 80), (30, 10, 100, 80)]),
        ],
        extract=lambda **kwargs: [["A", "1"], ["Tail", "final text"]],
    )
    calls = []

    def find(settings):
        calls.append(settings)
        return [complete] if settings["vertical_strategy"] == "explicit" else [short]

    page.find_tables = find
    monkeypatch.setattr(adapter, "ruled_regions", lambda page: [(0, 0, 100, 80)])
    monkeypatch.setattr(sys.modules["pdfplumber"], "open", lambda *a: pdf)
    args["text"] = "A 1\nTail final text"
    args["pages"][0]["end"] = len(args["text"])
    args["expected_text_digest"] = hashlib.sha256(args["text"].encode()).hexdigest()
    result = inspect_pdf_tables(**args)
    assert len(result["layout_candidates"]) == 2
    old, new = result["layout_candidates"]
    assert old["rows"] == [["A", "1"]]
    assert old["mapping"]["end"] == 3
    assert new["strategy"] == "ruled-region-complete"
    assert new["mapping"]["end"] == len(args["text"])
    assert new["bbox"] == [0, 0, 100, 80]
    assert new["rows"][-1] == ["Tail", "final text"]
    assert new["cell_bboxes"][-1] == [(0, 10, 30, 80), (30, 10, 100, 80)]
    assert new["status"] == "pending" and result["publication_allowed"] is False
    assert calls[-1]["explicit_horizontal_lines"] == [0, 10, 80]
