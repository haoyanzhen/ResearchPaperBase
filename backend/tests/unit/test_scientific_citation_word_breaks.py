import pytest

from rpb.adapters.research_scientific_review import canonical_draft, resolve_anchor


def source(excerpt, **properties):
    return {"source_kind": "full_text", "excerpt": excerpt, "evidence": {"id": "p"}, **properties}


@pytest.mark.parametrize(
    ("original", "quote"),
    [
        ("subdi-\nviding", "subdi-viding"),
        ("Con-\nversely", "Con-versely"),
        ("convo-\r\n lution", "convolution"),
        ("achiev-\rable precision", "achiev-able precision"),
        ("low-\nnoise", "low-noise"),
        ("de\u00ad\nblending", "deblending"),
        ("detec-\ntors", "detectors"),
        ("rep-\netition", "repetition"),
        ("tol-\nerance", "tolerance"),
    ],
)
def test_single_line_wrap_resolves_to_the_exact_original(original, quote):
    item = source("🌠 " + original + "。")
    assert resolve_anchor(item, quote) == (2, 2 + len(original))
    assert canonical_draft(f"Claim [p] «{quote}»", [item]) == f"Claim [p] «{original}»"


@pytest.mark.parametrize(
    ("text", "quote"),
    [
        ("low-\nnoise", "lownoise"),
        ("re-\nsign", "resign"),
        ("re-\ncover", "recover"),
        ("we re-\nsign, then resign", "resign"),
        ("pre-\nexisting plans or preexisting conditions", "preexisting"),
        ("pre-\nexisting", "preexisting"),
        ("mis-\nprint", "misprint"),
        ("trans-\nform", "transform"),
        ("anti-\nbody", "antibody"),
        ("co-\noperate", "cooperate"),
        ("gas-\nlight", "gaslight"),
        ("non-\nlinear", "nonlinear"),
        ("det-\nectors", "detectors"),
        ("detec-\ntors and DETEC-TORS", "detectors"),
        ("detec-\ntors and detectors", "detectors"),
        ("qhyp-\nnivex", "qhypnivex"),
        ("convo-lution", "convolution"),
        ("convo-\n\nlution", "convolution"),
        ("convo-\n\nlution", "convo-lution"),
        ("convo-\f lution", "convolution"),
        ("CLAUDE-\n1.3", "CLAUDE-1.3"),
        ("res-\nult", "result"),
        ("a-convo-\nlution", "a-convolution"),
        ("Convo-\nLution", "ConvoLution"),
        ("id_convo-\nlution", "id_convolution"),
        ("convo-\nlution2", "convolution2"),
        ("convo-\nlution here, CONVO-LUTION there", "convolution here"),
        ("convo-\nlution and convolution", "convolution"),
        ("low-\nnoise and low-noise", "low-noise"),
    ],
)
def test_real_hyphen_ambiguous_or_unverified_breaks_fail_closed(text, quote):
    assert resolve_anchor(source(text), quote) is None


def test_context_disambiguates_source_ranges_across_renderings():
    text = "first convo-\nlution, then convolution."
    assert resolve_anchor(source(text), "first convolution") == (0, text.index(","))
    assert resolve_anchor(source(text), "then convolution") == (text.index("then"), len(text) - 1)


def test_pdf_word_join_is_disabled_for_abstract_or_table():
    text = "convo-\nlution"
    assert resolve_anchor(source(text, source_kind="abstract_fallback"), "convolution") is None
    table = source(text, citation_structure="table", citation_cell_ranges=[[0, len(text)]])
    assert resolve_anchor(table, "convolution") is None
    assert resolve_anchor(table, "convo-lution") is None
    assert resolve_anchor(table, text) == (0, len(text))


def test_context_can_distinguish_literal_from_unsafe_possible_join():
    text = "we re-\nsign today, then resign tomorrow"
    assert resolve_anchor(source(text), "resign today") is None
    assert resolve_anchor(source(text), "resign tomorrow") == (text.index("resign"), len(text))


@pytest.mark.parametrize(
    ("prefix", "tail", "query"),
    [
        ("two-dfa-\nmino", "dfamino", "dfamino"),
        ("2dfa-\nmino", "dfamino", "dfamino"),
        ("dfa-\nmino2", "dfamino", "dfamino"),
        ("alpha-convo-\nlution", "convolution", "convolution"),
        ("pre-\nfix-\nation", "prefixation", "prefixation"),
        ("pre-\nfix-\nation", "fixation", "fixation"),
        ("pre-\nfix-\nation", "pre-fixation", "pre-fixation"),
        ("pre-\nfix-\nation", "prefix", "prefix"),
    ],
)
def test_competing_identifier_or_multiple_wraps_cannot_redirect_to_literal(prefix, tail, query):
    text = f"first {prefix}, then {tail}."
    assert resolve_anchor(source(text), query) is None
    assert resolve_anchor(source(text), "then " + query) == (text.index("then"), len(text) - 1)


def test_letter_minus_before_uppercase_record_does_not_become_one_identifier():
    text = "q-\nSTATUS"
    assert resolve_anchor(source(text), "q-STATUS") is None
    assert resolve_anchor(source(text), text) == (0, len(text))
    assert resolve_anchor(source(text + ", then q-STATUS"), "q-STATUS") is None
