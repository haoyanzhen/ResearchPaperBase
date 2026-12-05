import pytest

from rpb.modules.construction.domain.material_identity import (
    classify_material_match,
    normalized_material_title,
)


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("  Solar\t  WIND.TXT ", "solar wind"),
        ("Solar wind.md", "solar wind"),
        ("太阳风　 观测.rst", "太阳风 观测"),
        ("Model-v1.2", "model-v1.2"),
        ("a+b.py", "a+b"),
        ("v1.txt.pdf", "v1.txt"),
        (".txt", ""),
        ("   ", ""),
    ],
)
def test_project_material_title_key(title: str, expected: str) -> None:
    assert normalized_material_title(title) == expected


@pytest.mark.parametrize(
    ("left", "right", "expected"),
    [
        ("  Solar\tWind.TXT", "solar wind.md", "duplicate"),
        ("太阳风观测记录", "太阳风的观测记录", "distinct"),
        ("Report I", "Report II", "distinct"),
        ("A+B", "AB", "distinct"),
        ("", "Report", "needs_review"),
        (".txt", " ", "needs_review"),
    ],
)
def test_material_decision(left: str, right: str, expected: str) -> None:
    assert classify_material_match(left, right) == expected
    assert classify_material_match(right, left) == expected
