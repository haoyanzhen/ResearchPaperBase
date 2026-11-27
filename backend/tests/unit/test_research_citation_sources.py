import json

import pytest

from rpb.adapters.research_citation_sources import CitationDocument, bind_citation_documents


def test_bound_pages_and_lazy_proposals_use_original_document_coordinates(monkeypatch):
    text = "🌌Page zero.\nA bright-\r\nness followed."
    split = text.index("A ")
    doc = CitationDocument.from_locators(
        text,
        [
            {"page": 1, "start_offset": 0, "end_offset": 1},
            {"page": 1, "start_offset": 1, "end_offset": split},
            {"page": 2, "start_offset": split, "end_offset": len(text)},
        ],
    )
    calls = []

    def decide(pages):
        calls.append(pages)
        left = pages[1].index("-")
        return (), ((left, left + 3),)

    monkeypatch.setattr("rpb.adapters.research_citation_sources.document_breaks", decide)
    origin = split - 2
    item = {
        "source_kind": "full_text",
        "excerpt": text[origin:],
        "evidence": {
            "target": {"text_revision_id": "rev"},
            "locator": {"start_offset": origin, "end_offset": len(text)},
        },
    }
    (bound,) = bind_citation_documents((item,), {"rev": doc})
    assert json.dumps(bound) == json.dumps(item)
    assert bound.citation_join_ranges(0, len(item["excerpt"])) == ()
    assert not calls
    left = text.index("-") - origin
    assert bound.citation_join_ranges(2, len(item["excerpt"])) == ((left, left + 3),)
    assert bound.citation_join_ranges(2, len(item["excerpt"])) == ((left, left + 3),)
    assert calls == [(text[:split], text[split:])]
    for excluded in [
        dict(item, citation_structure="table"),
        dict(item, source_kind="abstract_fallback"),
    ]:
        assert bind_citation_documents([excluded], {"rev": doc}) == (excluded,)
        assert not hasattr(
            bind_citation_documents([excluded], {"rev": doc})[0], "citation_join_ranges"
        )
    assert bind_citation_documents((item,), {"different revision": doc})[0] is item
    with pytest.raises(ValueError, match="pinned text"):
        bind_citation_documents((dict(item, excerpt="stale"),), {"rev": doc})


def bound_source(text, layout, monkeypatch, page_ranges=None):
    ranges = page_ranges or [(0, len(text))]
    locators = [
        {"page": i + 1, "start_offset": lo, "end_offset": hi} for i, (lo, hi) in enumerate(ranges)
    ]
    doc = CitationDocument.from_locators(text, locators, lambda: b"%PDF-original")
    seen = []

    def extract(read_pdf, page):
        assert read_pdf() == b"%PDF-original"
        seen.append(page)
        return layout

    monkeypatch.setattr("rpb.adapters.research_citation_sources.extract_layout_page", extract)
    item = {
        "source_kind": "full_text",
        "evidence": {
            "id": "x",
            "target": {"text_revision_id": "authorized"},
            "locator": {"start_offset": 0, "end_offset": len(text)},
        },
        "excerpt": text,
    }
    return bind_citation_documents([item], {"authorized": doc})[0], seen


@pytest.mark.parametrize(
    ("text", "layout", "quote"),
    [
        (
            "🌒 a lar ger star would require a larger planet",
            "a larger star would require a larger planet",
            "a larger star would require a larger planet",
        ),
        (
            "A photometr y result: tr ansit eﬀect and the ot her parameters .",
            "A photometry result: transit effect and the other parameters.",
            "photometry result: transit effect and the other parameters.",
        ),
        ("original expl osion10.", "original explosion10.", "original explosion10."),
    ],
)
def test_layout_corroborates_pdf_spacing_and_ligatures_without_changing_offsets(
    text, layout, quote, monkeypatch
):
    from rpb.adapters.research_scientific_review import canonical_draft, resolve_anchor

    item, calls = bound_source(text, layout, monkeypatch)
    bounds = resolve_anchor(item, quote)
    assert bounds == (
        text.index(quote[:1], 2) if text.startswith("🌒") else (2 if text.startswith("A ") else 0),
        len(text),
    )
    assert (
        canonical_draft("result [x] «" + quote + "»", [item])
        == "result [x] «" + text[slice(*bounds)] + "»"
    )
    assert calls == [1]


@pytest.mark.parametrize(
    ("text", "layout", "quote"),
    [
        ("The rapist is here.", "The rapist is here.", "Therapist is here."),
        ("the cloud is now here", "a cloud is nowhere", "cloud is nowhere"),
        ("dose 1 2 m g", "dose 12 mg", "dose 12 mg"),
        ("a lar ger\n\nplanet", "a larger planet", "a larger planet"),
        (
            "a lar ger planet and a larger planet",
            "a larger planet and a larger planet",
            "a larger planet",
        ),
        ("a lar ger planet", "a larger planet and a lar ger planet", "a larger planet"),
        ("a lar ger planet", "", "a larger planet"),
        ("loss ≤ 3 %", "loss < 3%", "loss < 3%"),
        ("the lar ger star", "the larger star", "the smaller star"),
        ("prefix ﬁ", "prefix fi", "prefix f"),
    ],
)
def test_layout_cannot_certify_changed_ambiguous_or_unavailable_evidence(
    text, layout, quote, monkeypatch
):
    from rpb.adapters.research_scientific_review import resolve_anchor

    item, _ = bound_source(text, layout, monkeypatch)
    assert resolve_anchor(item, quote) is None


def test_layout_cannot_join_pages_or_consume_untrusted_hint(monkeypatch):
    from rpb.adapters.research_scientific_review import resolve_anchor

    text = "a lar ger planet"
    item, calls = bound_source(text, "a larger planet", monkeypatch, [(0, 5), (5, len(text))])
    assert resolve_anchor(item, "a larger planet") is None
    assert not calls
    assert resolve_anchor({**item, "confirms_layout": True}, "a larger planet") is None


def test_uneditable_competitor_does_not_hide_a_unique_literal_phrase(monkeypatch):
    from rpb.adapters.research_scientific_review import resolve_anchor

    text = "Cells move a part away; distinct cells come apart slowly."
    bound, calls = bound_source(text, text, monkeypatch)
    assert resolve_anchor(bound, "a part") == (11, 17)
    assert not calls


def test_layout_pdf_read_rechecks_current_permission_before_opening_file(monkeypatch):
    from contextlib import contextmanager

    from rpb.adapters.research_scientific_review import resolve_anchor

    raw = "original expl osion10."
    reads = []
    revoked = False
    locked = False

    @contextmanager
    def permit():
        nonlocal locked
        if revoked:
            raise PermissionError("access revoked")
        locked = True
        try:
            yield
        finally:
            locked = False

    def read():
        assert locked
        reads.append(True)
        return b"%PDF-pinned"

    def isolated(read_pdf, page):
        assert read_pdf() == b"%PDF-pinned"
        assert not locked
        return "original explosion10."

    monkeypatch.setattr("rpb.adapters.research_citation_sources.extract_layout_page", isolated)
    doc = CitationDocument.from_locators(
        raw, [{"page": 1, "start_offset": 0, "end_offset": len(raw)}], read
    )
    item = dict(
        source_kind="full_text",
        excerpt=raw,
        evidence={
            "target": {"text_revision_id": "r"},
            "locator": {"start_offset": 0, "end_offset": len(raw)},
        },
    )
    (bound,) = bind_citation_documents([item], {"r": doc}, permit_pdf=permit)
    revoked = True
    with pytest.raises(PermissionError):
        resolve_anchor(bound, "original explosion10.")
    assert not reads
    revoked = False
    assert resolve_anchor(bound, "original explosion10.") == (0, len(raw))
    assert reads == [True]
