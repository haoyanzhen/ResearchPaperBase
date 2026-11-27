import pytest

from rpb.adapters.research_completeness_review import completeness_issues

SOURCE = (
    "A more complete model thus corresponds to a Poisson–Gaussian mixture, "
    "leading to more intricate likelihood functions."
)
WRONG = (
    "Real detectors introduce additional Gaussian readout noise, "
    "meaning the complete model is a Poisson–Gaussian mixture."
)


def check(claim, *sources):
    return completeness_issues([(tuple(("paper", quote) for quote in sources), claim)])


@pytest.mark.parametrize(
    "answer",
    [
        WRONG,
        "The Poisson–Gaussian mixture is a complete model.",
        "完整的探测器模型是泊松–高斯混合模型。",
        "泊松–高斯混合模型是完整的。",
        "The Poisson–Gaussian mixture accounts for all detector noise.",
        "泊松–高斯混合模型涵盖了所有探测器噪声。",
        "The Poisson–Gaussian mixture provides a complete model.",
        "The Poisson–Gaussian mixture accounts for every detector-noise source.",
        "泊松–高斯混合模型囊括全部探测器噪声项。",
    ],
)
def test_stronger_model_claim_requires_direct_evidence(answer):
    assert check(answer, SOURCE)


@pytest.mark.parametrize(
    "answer",
    [
        "A Poisson–Gaussian mixture is a more complete model.",
        "The Poisson–Gaussian mixture is not a complete model.",
        "It is unknown whether the complete model is a Poisson–Gaussian mixture.",
        "这并不意味着泊松–高斯混合模型是完整的。",
        "更完整的模型是泊松–高斯混合模型。",
        "A Poisson–Gaussian mixture describes the additional noise.",
    ],
)
def test_comparative_nonclaim_and_negation_pass(answer):
    assert not check(answer, SOURCE)


@pytest.mark.parametrize(
    "other",
    [
        "The complete calibration model is linear.",
        "A complete calibration model is a Poisson–Gaussian mixture.",
        "A Poisson–Gaussian mixture is not a complete model.",
    ],
)
def test_unrelated_or_negated_absolute_claim_does_not_support_it(other):
    assert check(WRONG, SOURCE + " " + other)


def test_complete_for_same_model_with_same_scope_is_permitted():
    explicit = "Under ideal conditions, the complete model is a Poisson–Gaussian mixture."
    assert not check("在理想条件下，完整模型是泊松–高斯混合模型。", SOURCE, explicit)
    assert check(WRONG, SOURCE, explicit)
    assert not check(WRONG, SOURCE, "The complete model is a Poisson–Gaussian mixture.")


def test_unrelated_model_or_nonmodel_mention_cannot_trigger_guard():
    assert not check("The complete catalogue lists Poisson–Gaussian mixtures.", SOURCE)
    assert not check("The complete calibration model is linear.", SOURCE)
    assert not check("The complete model is Gaussian.", SOURCE)


def test_unrelated_citation_cannot_supply_condition_to_another_claim():
    explicit = "The complete model is a Poisson–Gaussian mixture."
    assert completeness_issues(
        [((("x", explicit),), "The mixture is discussed here."), ((("y", SOURCE),), WRONG)]
    )


def test_negated_scope_is_distinct_and_explicit_exhaustiveness_is_supported():
    limited = "Under ideal conditions, the complete model is a Poisson–Gaussian mixture."
    different = "Under non-ideal conditions, the complete model is a Poisson–Gaussian mixture."
    assert check(different, SOURCE, limited)
    affirmative = "The Poisson–Gaussian mixture is an exhaustive noise model."
    assert not check(WRONG, SOURCE, affirmative)


def test_chinese_scope_keeps_its_polarity():
    source = "Under ideal conditions, the complete model is a Poisson–Gaussian mixture."
    assert check("在非理想条件下，完整模型是泊松–高斯混合模型。", SOURCE, source)
    assert not check("在理想条件下，完整模型是泊松–高斯混合模型。", SOURCE, source)


IN_DOMAIN = (
    "Pixel noise is purely Poisson-distributed—a valid approximation "
    "in photon-limited regimes—real detectors introduce additional Gaussian readout noise."
)


@pytest.mark.parametrize(
    "answer",
    [
        "Pure Poisson noise is a valid approximation only in photon-limited regimes.",
        "纯泊松噪声仅在光子受限条件下才是有效近似。",
    ],
)
def test_subset_not_sole_application_domain(answer):
    assert check(answer, IN_DOMAIN)
    explicit = IN_DOMAIN.replace("in photon-limited", "only in photon-limited")
    assert not check(answer, explicit)


@pytest.mark.parametrize(
    "answer",
    [
        "Pure Poisson noise is a valid approximation in photon-limited regimes.",
        "Pure Poisson noise is a valid approximation not only in photon-limited regimes.",
        "Pure Poisson noise does not describe all detector noise.",
        "泊松噪声在光子受限条件下是有效近似；它不能描述所有探测器噪声。",
    ],
)
def test_nonexclusive_comparison_not_misclassified(answer):
    assert not check(answer, IN_DOMAIN)


@pytest.mark.parametrize(
    "negated",
    [
        "The complete model is not a Poisson–Gaussian mixture.",
        "完整模型不是泊松–高斯混合模型。",
    ],
)
def test_negated_model_identity_cannot_supply_positive_support(negated):
    assert check(WRONG, SOURCE, negated)
    assert not check(negated, negated)


def test_exclusivity_must_modify_domain_not_subject():
    subject_only = "Only pure Poisson noise is a valid approximation in photon-limited regimes."
    domain_only = "Pure Poisson noise is a valid approximation in photon-limited regimes only."
    claim = "Pure Poisson noise is a valid approximation only in photon-limited regimes."
    assert check(claim, subject_only)
    assert not check(claim, domain_only)
    assert check(domain_only, IN_DOMAIN)
    assert not check(subject_only, IN_DOMAIN)
