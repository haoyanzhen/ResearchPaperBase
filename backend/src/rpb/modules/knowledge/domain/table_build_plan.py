"""Separate embedding children from graph source ranges of logical tables."""

from dataclasses import dataclass

from rpb.modules.knowledge.domain.chunking import PassageTokenizer, TextSlice
from rpb.modules.knowledge.domain.table_fragments import TableFragment, document_fragments
from rpb.modules.knowledge.domain.table_manifest import TableManifest, freeze_manifest
from rpb.modules.knowledge.domain.table_notes import TableEvidenceRange, table_evidence_ranges


@dataclass(frozen=True)
class TableBuildPlan:
    manifest_digest: str
    vector_parts: tuple[TextSlice | TableFragment, ...]
    graph_parts: tuple[TextSlice | TableEvidenceRange, ...]


def plan_table_build(
    text: str, tokenizer: PassageTokenizer, manifest: TableManifest
) -> TableBuildPlan:
    """No trust upgrade: the caller still owns source verification and fencing.

    Each graph source is a real contiguous range, independent of E5 children.
    Body and external notes are separate graph sources with one logical table ID.
    Their complete range set must be supplied as context without invented joins.
    """
    _, digest = freeze_manifest(text, manifest)
    vectors = document_fragments(
        text, tokenizer, manifest.tables, text_revision=manifest.text_revision
    )
    graph: list[TextSlice | TableEvidenceRange] = [
        p for p in vectors if not isinstance(p, TableFragment)
    ]
    for table in manifest.tables:
        graph.extend(table_evidence_ranges(text, table, text_revision=manifest.text_revision))
    return TableBuildPlan(
        digest, vectors, tuple(sorted(graph, key=lambda part: (part.start, part.end)))
    )
