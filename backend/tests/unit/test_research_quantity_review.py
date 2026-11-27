import pytest

from rpb.adapters.research_quantity_review import quantity_issues
from rpb.adapters.research_scientific_review import cited_claims

DEFINITION = "β bounds the deviation from this nominal value."
TREND = "At high SNR β becomes negligible."
QUESTION = "高信噪比下方差偏差项和估计器方差如何变化？"


def audit(draft, source=None):
    return quantity_issues(
        cited_claims(draft),
        [{"evidence": {"id": "p"}, "excerpt": source or f"{DEFINITION} {TREND}"}],
        QUESTION,
    )


@pytest.mark.parametrize(
    "claim",
    [
        "The variance bound becomes negligible.",
        "高信噪比下方差界可忽略。",
        "β bounds the variance itself, and deviation from nominal variance is a separate issue.",
    ],
)
def test_mislabeled_bound_is_rejected_even_without_math_symbol(claim):
    assert audit(f"{claim} [p] «{DEFINITION}» [p] «{TREND}»")


def test_trend_claim_needs_paper_trend_not_only_definition():
    claim = "The bound β on deviation from nominal variance becomes negligible."
    assert audit(f"{claim} [p] «{DEFINITION}»")
    assert not audit(f"{claim} [p] «{DEFINITION}» [p] «{TREND}»")


def test_definition_then_trend_with_separate_citations():
    draft = f"β bounds the deviation from nominal variance. [p] «{DEFINITION}»"
    assert not audit(f"{draft}\nAt high SNR β becomes negligible. [p] «{TREND}»")
    assert audit(f"At high SNR β becomes negligible. [p] «{TREND}»")
    assert not audit(f"At high SNR θ becomes negligible. [p] «{TREND}»")


def test_variance_bounds_on_an_unrelated_quantity_do_not_inherit_definition():
    assert not audit(f"The variance bound θ is 3. [p] «{DEFINITION}»")
    assert not audit(
        "The variance bound is 3. [p] «The variance bound is 3.»", "The variance bound is 3."
    )


def test_unspecified_definition_cannot_license_vanishing_variance():
    source = "The variance bound β becomes negligible at high SNR."
    bad = "The variance itself tends to zero; the bound is undefined."
    assert audit(f"{bad} [p] «{source}»", source)
    good = "At high SNR β becomes negligible; what it bounds is not defined."
    assert not audit(f"{good} [p] «{source}»", source)


def test_named_deviation_bound_can_refer_to_previous_definition():
    first = f"β bounds the deviation from nominal variance. [p] «{DEFINITION}»"
    assert not audit(f"{first}\nThe deviation bound β becomes negligible. [p] «{TREND}»")


def test_unknown_definition_does_not_authorize_calling_it_variance_bound():
    source = "The variance bound β becomes negligible at high SNR."
    bad = "The variance bound β becomes negligible, but the bounded quantity is not defined."
    assert audit(f"{bad} [p] «{source}»", source)


def test_denial_of_direct_variance_bound_can_accompany_correct_definition():
    good = "β does not bound the variance itself; it bounds deviation from nominal variance."
    assert not audit(f"{good} [p] «{DEFINITION}»")
    assert not audit(f"The variance does not tend to zero. [p] «{TREND}»")


def test_deictic_definition_requires_the_source_clause_naming_nominal_reference():
    before = "Here,σ 2J,j(n)denotes the nominal variance of the estimator"
    after = "whileβ J,j(n)bounds the deviation from this nominal value5."
    source = f"{before}, {after}"
    claim = "β bounds the deviation from nominal variance σ²J,j(n)."
    assert audit(f"{claim} [p] «{after}»", source)
    assert not audit(f"{claim} [p] «{before}» [p] «{after}»", source)
    assert not audit(f"{claim} [p] «{source}»", source)


def test_first_repair_feedback_identifies_exact_continuous_definition():
    first = "σ 2J,j(n)denotes the nominal variance of the estimator"
    second = "whileβ J,j(n)bounds the deviation from this nominal value5"
    source = f"Here,{first}, {second}. {TREND}"
    findings = audit(f"The variance bound β becomes negligible. [p] «{TREND}»", source)
    assert any(f"«{first}, {second}»" in finding for finding in findings)
    assert not any(
        "«" in finding
        for finding in audit(
            f"The variance bound β becomes negligible. [p] «{TREND}»",
            f"The variance bound β. {TREND}",
        )
    )


def test_latex_with_subscripts_needs_same_definition_and_nominal_antecedent():
    before = "σ 2J,j(n)denotes the nominal variance of the estimator"
    after = "whileβ J,j(n)bounds the deviation from this nominal value"
    trend = "In the high-SNR regime,βJ,j(n) becomes negligible"
    concentration = "allowing the estimator’s variance to concentrate sharply aroundσ 2J,j(n)"
    definition = f"{before}, {after}."
    source = f"{definition} {trend}, {concentration}."
    beta, sigma = r"$\beta_{J,j(n)}$", r"$\sigma^2_{J,j(n)}$"
    bad = (
        f"方差界的偏差项 {beta} 变得可忽略。 [p] «{trend}»\n"
        f"估计器的方差紧密集中在名义方差 {sigma} 附近。 [p] «{concentration}»\n"
        f"{beta} 界定的是与名义值 {sigma} 的偏差，其变得可忽略。 [p] «{after}»"
    )
    findings = audit(bad, source)
    assert any("Identify β" in f and before in f for f in findings)
    assert any("identify σ" in f and before in f for f in findings)
    assert any("this nominal value" in f and before in f for f in findings)
    good = (
        f"估计器方差相对名义方差 {sigma} 的偏差由 {beta} 约束。 [p] «{definition}»\n"
        f"高信噪比下，{beta} 可忽略。 [p] «{trend}»\n"
        f"估计器的方差集中在 {sigma} 附近。 [p] «{concentration}»"
    )
    assert not audit(good, source)


def test_already_named_nominal_reference_can_be_used_in_a_supported_concentration_claim():
    first = "σ 2J,j(n)denotes the nominal variance of the estimator"
    last = "whileβ J,j(n)bounds the deviation from this nominal value"
    definition = f"{first}, {last}."
    trend = "allowing the estimator’s variance to concentrate sharply aroundσ 2J,j(n)"
    source = f"{definition} {TREND} {trend}."
    beta, sigma = r"$\beta_{J,j(n)}$", r"$\sigma^2_{J,j(n)}$"
    prior = f"{sigma} 是估计器的名义方差，{beta} 约束对名义方差的偏差。 [p] «{definition}»\n"
    middle = f"高信噪比下，偏差界 {beta} 可忽略。 [p] «{TREND}»\n"
    claim = f"方差集中在名义方差 {sigma} 附近。"
    assert not audit(f"{prior}{middle}{claim} [p] «{trend}»", source)
    assert audit(f"{claim} [p] «{trend}»", source)
    assert audit(f"{prior}{middle}{claim} [p] «{TREND}»", source)
    assert audit(f"{prior}{middle}{claim} [p] «{definition}»", source)
    assert audit(f"{prior}{middle}{claim.replace('J,j(n)', 'K,k(n)')} [p] «{trend}»", source)
    items = [{"evidence": {"id": k}, "excerpt": source} for k in ("p", "q")]
    assert quantity_issues(cited_claims(f"{prior}{middle}{claim} [q] «{trend}»"), items, QUESTION)


def test_explicit_definition_and_trend_can_use_two_passage_ids():
    definition = (
        "σ denotes the nominal variance of the estimator, "
        "while β bounds the deviation from this nominal value."
    )
    trend = "The estimator variance concentrates around σ."
    claim = "Estimator variance concentrates around the nominal variance σ."
    items = [
        {"evidence": {"id": "d"}, "excerpt": definition},
        {"evidence": {"id": "t"}, "excerpt": trend},
    ]
    assert not quantity_issues(
        cited_claims(f"{claim} [d] «{definition}» [t] «{trend}»"), items, QUESTION
    )
