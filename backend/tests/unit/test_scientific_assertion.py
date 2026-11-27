import pytest

from rpb.modules.knowledge.domain.scientific_assertion import project_assertion


@pytest.mark.parametrize(
    "sentence,mode,negative,attribution",
    [
        ("PSF fitting only estimates flux in saturated images.", None, None, None),
        ("PSF fitting estimates flux.", "asserted", False, None),
        ("PSF fitting estimates flux only in isolated fields.", "necessary_only", False, None),
        ("PSF fitting does not estimate flux in saturated images.", "asserted", True, None),
        (
            "Adorf reports that PSF fitting estimates flux only in isolated fields.",
            "necessary_only",
            False,
            "Adorf",
        ),
        ("We will test whether PSF fitting estimates flux.", None, None, None),
    ],
)
def test_qualified_assertion(sentence, mode, negative, attribution):
    a, b = sentence.index("PSF fitting"), sentence.index("flux")
    args = ((a, a + len("PSF fitting")), (b, b + len("flux")))
    claim = project_assertion(sentence, 0, len(sentence), *args)
    if mode is None:
        assert claim is None
    else:
        assert (claim["assertion_mode"], claim["negative"], claim["attributed_to"]) == (
            mode,
            negative,
            attribution,
        )
    assert project_assertion(sentence, 0, len(sentence), *reversed(args)) is None
    if a:
        assert project_assertion(sentence, a, len(sentence), *args) is None


def test_computed_from_retains_main_clause_direction():
    text = "The bound is computed from the matrix, which quantifies the sensitivity."

    def check(sentence):
        return project_assertion(sentence, 0, len(sentence), (4, 9), (31, 37))

    assert text[31:37] == "matrix"
    assert check(text)["predicate"] == "computed_from"
    assert check(text.replace("sensitivity.", "sensitivity only under symmetry.")) is None
