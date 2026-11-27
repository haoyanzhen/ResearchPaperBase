import sys
from unittest.mock import Mock

from dehyphen.dehyphen import Scorer

from rpb.adapters import research_dehyphen as engine
from rpb.adapters import research_dehyphen_models as models
from rpb.adapters.research_scientific_review import resolve_anchor


class Bound(dict):
    pass


def test_hints_are_lazy_local_and_composable():
    text = "🌌 pos-\r\nition in low-\nnoise detec-\ntors"
    item = Bound(source_kind="full_text", excerpt=text)
    item.citation_join_ranges = Mock(return_value=[(5, 8)])
    assert resolve_anchor(item, "low-noise detectors") == (17, len(text))
    item.citation_join_ranges.assert_not_called()
    assert resolve_anchor(item, "position in low-noise detectors") == (2, len(text))
    item.citation_join_ranges.assert_called_once_with(2, len(text))
    assert resolve_anchor(item, "position in lownoise detectors") is None
    assert resolve_anchor(item, "position in LOW-noise detectors") is None


def test_mapping_key_is_untrusted_and_uncertified_duplicates_fail_before_scoring():
    item = Bound(source_kind="full_text", excerpt="pos-\nition and position")
    item.citation_join_ranges = Mock(side_effect=AssertionError("refusal must not load scorer"))
    assert resolve_anchor(item, "position") is None
    assert (
        resolve_anchor(
            dict(source_kind="full_text", excerpt="pos-\nition", citation_join_ranges=[[3, 5]]),
            "position",
        )
        is None
    )


def test_other_sources_table_boundaries_and_separate_labels_remain_strict():
    for kwargs in (
        dict(source_kind="abstract"),
        dict(source_kind="full_text", citation_structure="table", citation_cell_ranges=[[0, 10]]),
    ):
        item = Bound(excerpt="pos-\nition", **kwargs)
        item.citation_join_ranges = Mock(side_effect=AssertionError("not prose full text"))
        assert resolve_anchor(item, "position") is None
    text = "pos-\nition q-\nSTATUS"
    item = Bound(excerpt=text, source_kind="full_text")
    item.citation_join_ranges = Mock(return_value=[(3, 5)])
    assert resolve_anchor(item, "position q-STATUS") is None
    item.citation_join_ranges = Mock(return_value=[(3, 5), (12, 14)])
    assert resolve_anchor(item, "position qSTATUS") is None


def test_native_document_spelling_votes_keep_original_offsets(monkeypatch):
    # Native dehyphen uses the decision from the other page before any LM call.
    scorer = Scorer()
    scorer.score = Mock(side_effect=AssertionError("full-document spelling is decisive"))
    monkeypatch.setattr(engine, "_local_scorer", lambda path: scorer)
    pages = ("🌌 pos- \r\n  ition in low-\nnoise text.", "position low-noise")
    assert engine.document_breaks(pages) == (((5, 11),), ())


def test_unavailable_or_damaged_weights_make_no_requests(monkeypatch, tmp_path):
    monkeypatch.setenv("RPB_DEHYPHEN_CACHE", str(tmp_path))
    monkeypatch.setattr(engine, "FlairScorer", Mock(side_effect=AssertionError("no model")))
    pages = ("pos-\nition", "")
    assert engine.document_breaks(pages) == ((), ())
    directory = tmp_path / "embeddings"
    directory.mkdir()
    for name in models.WEIGHTS:
        (directory / name).write_bytes(b"bad weights")
    assert engine.document_breaks(pages) == ((), ())


def test_setup_invalid_import_preserves_existing_file(monkeypatch, tmp_path):
    import pytest

    target = tmp_path / "dest"
    source = tmp_path / "origin"
    for dest in (target, source):
        (dest / "embeddings").mkdir(parents=True)
    name = next(iter(models.WEIGHTS))
    installed = target / "embeddings" / name
    installed.write_bytes(b"prior file")
    (source / "embeddings" / name).write_bytes(b"unverified file")
    monkeypatch.setattr(
        sys, "argv", ["rpb-dehyphen-setup", "--cache", str(target), "--from-cache", str(source)]
    )
    with pytest.raises(ValueError, match="SHA-256"):
        models.main()
    assert installed.read_bytes() == b"prior file"
    assert list(installed.parent.iterdir()) == [installed]


def test_native_join_cannot_override_lexical_or_revision_hyphen(monkeypatch):
    class JoinAll(Scorer):
        def score(self, texts):
            return [1, 1, 0]

    monkeypatch.setattr(engine, "_local_scorer", lambda _: JoinAll())
    source = "we re-\nsign; pre-\nexisting; low-\nnoise; seri-\nously."
    other = "resign preexisting lownoise seriously; marked-seri-ously!"
    assert engine.document_breaks((source, other)) == ((), ())
    # The extra explicit spelling on a different page is the reason that the
    # native vote for seri-/ously cannot be trusted on this revision.
    assert engine.document_breaks((source, "resign preexisting lownoise seriously"))[0]
    for left, right in (("re", "sign"), ("pre", "existing"), ("low", "noise")):
        item = Bound(excerpt=f"{left}-\n{right}", source_kind="full_text")
        item.citation_join_ranges = Mock(return_value=[(len(left), len(left) + 2)])
        assert resolve_anchor(item, left + right) is None
