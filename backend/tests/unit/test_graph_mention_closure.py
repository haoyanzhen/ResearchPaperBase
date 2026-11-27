import pytest
from rpb.adapters.knowledge_graph_mentions import check_native_membership

NEW = {"extractor_entity_mentions_revision": "entity-mentions-v1"}
NODE = {"id": "n", "identity_key": "mention-entity:literal"}


def test_legacy_label_prefix_is_not_a_native_format_marker():
    check_native_membership({}, set(), [NODE], [])


def test_new_empty_report_cannot_admit_unreplayed_node():
    with pytest.raises(ValueError):
        check_native_membership(NEW, set(), [NODE], [])


def test_native_edge_without_any_native_report_is_rejected():
    with pytest.raises(ValueError):
        check_native_membership(
            {},
            set(),
            [],
            [dict(source_id="a", target_id="b", extractor_revision="entity-mentions-v1")],
        )


def test_legacy_disguise_cannot_attach_to_native_entity():
    with pytest.raises(ValueError):
        check_native_membership(
            NEW,
            {"n"},
            [NODE],
            [dict(source_id="paper", target_id="n", extractor_revision="single-slice-partial-v1")],
        )


def test_structural_edges_remain_legal():
    check_native_membership(
        NEW,
        {"n"},
        [NODE],
        [
            dict(
                source_id="chunk", target_id="paper", extractor_revision="single-slice-partial-v1"
            ),
            dict(source_id="paper", target_id="n", extractor_revision="entity-mentions-v1"),
        ],
    )
