import pytest

from rpb.adapters.research_attribution_review import prepare_attribution

WORKS = (
    "Early investigations can be traced back to the seminal works by Van Altena and Auer (1975)\n"
    "and Lindegren (1978), who explored how sampling affects positional accuracy."
)
MODEL = (
    "Bouquillon et al. (2017) analyze the\nprecision of moving sources.\n"
    "In their formulation, motion blurs the image."
)


def review(text, claim, quote, question="", **extra):
    item = {"excerpt": text, "evidence": {"id": "ref"}, **extra}
    draft = f"{claim} [ref] «{quote}»"
    return prepare_attribution(draft, [item], question)


def test_relative_clause_restores_authors_without_rewriting_text():
    quote = WORKS[WORKS.index("who") :]
    claim = "Van Altena and Auer (1975) and Lindegren (1978) explored sampling effects."
    draft, errors = review(WORKS, claim, quote)
    assert not errors
    assert draft.endswith("«" + WORKS[WORKS.index("Van Altena") :] + "»")


@pytest.mark.parametrize(
    "claim",
    [
        "在 Bouquillon 等人的模型中，运动会导致成像模糊。",
        "In the model by Bouquillon et al., motion blurs the image.",
    ],
)
def test_possessive_restores_study_in_same_excerpt(claim):
    draft, errors = review(MODEL, claim, "In their formulation, motion blurs the image.")
    assert not errors and draft.endswith("«" + MODEL + "»")


@pytest.mark.parametrize(
    ("source", "claim"),
    [
        (MODEL, "Smith et al. report motion blurs the image."),
        (MODEL, "Bouquillon et al. (2018) report motion blurs the image."),
        (
            "Bouquillon et al. (2015) report another result. " + MODEL,
            "Bouquillon et al. report blur.",
        ),
        (
            MODEL.replace("moving sources", "the results of Smith et al. (2010)"),
            "Bouquillon et al. report blur.",
        ),
        (
            "Another result. In their formulation, motion blurs the image.",
            "Bouquillon et al. report blur.",
        ),
    ],
)
def test_unconfirmed_author_cannot_enlarge_anchor(source, claim):
    quote = "In their formulation, motion blurs the image."
    draft, errors = review(source, claim, quote)
    assert errors and draft.endswith("«" + quote + "»")


def test_swapped_years_cannot_resolve_relative_clause():
    claim = "Van Altena and Auer (1978) and Lindegren (1975) explored sampling."
    assert review(WORKS, claim, WORKS[WORKS.index("who") :])[1]


def test_table_boundaries_preserved():
    quote = "In their formulation, motion blurs the image."
    _, errors = review(
        MODEL,
        "Bouquillon et al. report blur.",
        quote,
        citation_structure="table",
        citation_cell_ranges=[(MODEL.index(quote), len(MODEL))],
    )
    assert errors


def test_short_answer_still_expands_source_author():
    quote = "In their formulation, motion blurs the image."
    claim = "Motion blurs the image."
    assert review(MODEL, claim, quote) == (f"{claim} [ref] «{MODEL}»", [])


def test_alternative_author_without_year_blocks_pronoun_resolution():
    source = MODEL.replace("moving sources", "a model by Smith")
    assert review(
        source,
        "Bouquillon et al. report motion blur.",
        "In their formulation, motion blurs the image.",
    )[1]


def test_same_surname_distinct_year_resolves_when_claim_names_date():
    source = "Bouquillon et al. (2015) report another result. " + MODEL
    claim = "Bouquillon et al. (2017) report motion blur."
    draft, errors = review(source, claim, "In their formulation, motion blurs the image.")
    assert not errors and "«" + MODEL + "»" in draft


def test_duplicate_surface_and_cross_item_parent_do_not_synthesize_an_author_span():
    quote = "In their formulation, motion blurs the image."
    items = [
        {"evidence": {"id": "a"}, "excerpt": MODEL},
        {"evidence": {"id": "b"}, "excerpt": quote},
    ]
    draft = f"Bouquillon et al. report motion blur. [b] «{quote}»"
    repaired, errors = prepare_attribution(draft, items)
    assert errors and repaired == draft
    draft = f"Bouquillon et al. report motion blur. [a] «{quote}»"
    items[0]["excerpt"] = MODEL + "\n" + MODEL
    repaired, _ = prepare_attribution(draft, items)
    from rpb.adapters.research_scientific_review import citation_issues

    assert repaired == draft and citation_issues(draft, items)


JAKOBSEN = (
    "In parallel, Jakobsen et al. (1992) applied the CRLB framework to stellar photometry. "
    "They derived an expression valid for arbitrary PSFs and degrees of crowding, "
    "independent of processing."
)


@pytest.mark.parametrize("fragment", ["They derived", "valid for arbitrary", "independent of"])
def test_mid_clause_result_recovers_the_named_study(fragment):
    quote = JAKOBSEN[JAKOBSEN.index(fragment) :]
    result, errors = review(JAKOBSEN, "Jakobsen 等人 (1992) 的表达式独立于处理方法。", quote)
    assert not errors
    assert result.endswith("«" + JAKOBSEN[JAKOBSEN.index("Jakobsen") :] + "»")


@pytest.mark.parametrize(
    "alternative",
    [
        JAKOBSEN.replace("stellar photometry", "a model by Smith"),
        JAKOBSEN.replace("They derived", "Smith et al. (1993) report other findings. They derived"),
    ],
)
def test_mid_clause_result_cannot_attach_another_teams_findings(alternative):
    quote = alternative[alternative.index("valid for arbitrary") :]
    _, errors = review(
        alternative, "Jakobsen et al. (1992) report that the result is general.", quote
    )
    assert errors


def test_possessive_with_another_named_method_owner_remains_unresolved():
    source = (
        "Bouquillon et al. (2017) studied methods from Jones. In their formulation, flux is fixed."
    )
    assert review(
        source, "Bouquillon et al. report fixed flux.", "In their formulation, flux is fixed."
    )[1]


def test_suffix_attribution_must_agree_with_the_unique_source_author():
    quote = "In their formulation, motion blurs the image."
    assert review(MODEL, "Motion blurs the image, according to Smith.", quote)[1]
    corrected, errors = review(MODEL, "Motion blurs the image, according to Bouquillon.", quote)
    assert not errors and corrected.endswith("«" + MODEL + "»")


def test_relative_clause_quoted_after_who_rejects_wrong_name():
    quote = "explored how sampling affects positional accuracy."
    assert review(WORKS, "Smith et al. (2001) explored these effects.", quote)[1]
    draft, errors = review(WORKS, "They explored the effects of sampling.", quote)
    assert not errors and "«Van Altena and Auer" in draft


def test_question_name_constrains_but_never_supplies_an_antecedent():
    quote = "In their formulation, motion blurs the image."
    assert review(MODEL, "They found motion blur.", quote, "What did Smith find?")[1]
    draft, errors = review(MODEL, "They found motion blur.", quote, "What did Bouquillon find?")
    assert not errors and draft.endswith("«" + MODEL + "»")
    assert review(quote, "They found motion blur.", quote, "What did Bouquillon find?")[1]


def test_relative_clause_cannot_reassign_following_named_subject():
    text = WORKS[:-1] + "; Smith reported a different value."
    assert review(text, "They reported a different value.", "reported a different value.")[1]
