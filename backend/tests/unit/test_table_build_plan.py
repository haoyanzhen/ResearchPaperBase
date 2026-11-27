from test_table_notes import sample
from test_table_structure import Characters

from rpb.modules.knowledge.domain.table_build_plan import plan_table_build
from rpb.modules.knowledge.domain.table_fragments import TableFragment
from rpb.modules.knowledge.domain.table_manifest import TableManifest
from rpb.modules.knowledge.domain.table_notes import TableEvidenceRange


def test_graph_uses_real_logical_ranges_and_keeps_prose_between_note_and_body():
    text, table = sample()
    manifest = TableManifest("a" * 64, table.source_digest, "v1", "reviewed-source", (table,))
    plan = plan_table_build(text, Characters(), manifest)
    assert [(p.start, p.end) for p in plan.graph_parts if isinstance(p, TableEvidenceRange)] == [
        (table.start, table.end),
        (table.notes[0].start, table.notes[0].end),
    ]
    assert len(plan.graph_parts) == len(plan.vector_parts) == 3
    assert all(
        "Unrelated" not in p.text for p in plan.graph_parts if isinstance(p, TableEvidenceRange)
    )
    assert len([p for p in plan.vector_parts if isinstance(p, TableFragment)]) == 2


def test_graph_whole_table_does_not_shrink_to_embedding_child():
    from test_table_fragments import sample as large_sample

    text, table = large_sample()
    manifest = TableManifest("a" * 64, table.source_digest, "v1", "reviewed-source", (table,))
    plan = plan_table_build(text, Characters(), manifest)
    assert len(plan.vector_parts) == 6
    assert len(plan.graph_parts) == 1
    assert (plan.graph_parts[0].start, plan.graph_parts[0].end) == (0, len(text))
    assert plan.graph_parts[0].text == text
