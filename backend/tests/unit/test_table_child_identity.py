from types import SimpleNamespace
from uuid import NAMESPACE_URL, uuid4, uuid5

import pytest
from test_table_fragments import sample

from rpb.adapters import knowledge_table_links as links
from rpb.modules.account_config.application.ports import AccountError
from rpb.modules.knowledge.domain.table_manifest import TableManifest, freeze_manifest


def test_child_identity_must_own_its_actual_source_range(monkeypatch):
    text, t = sample()
    manifest = TableManifest("a" * 64, t.source_digest, "v1", "review", (t,))
    _, digest = freeze_manifest(text, manifest)
    project = uuid4()
    row1 = next(r for r in t.regions if r.id == "r1")
    root = str(uuid5(NAMESPACE_URL, f"rpb/table-source/{project}/{digest}/t/t"))
    monkeypatch.setattr(links, "read_table_manifest", lambda *a, **k: manifest)
    row = dict(
        asset_revision=uuid4(),
        text_revision_id=uuid4(),
        start_offset=row1.start,
        end_offset=row1.end,
        table_structure=dict(
            role="vector_child",
            manifest_digest=digest,
            table_id="t",
            structure_id="r2",
            graph_source_ids=[root],
            header_ids=["h"],
            shared_cell_ids=[],
            note_ids=[],
        ),
    )
    with pytest.raises(AccountError):
        links.source_context(
            SimpleNamespace(scalar=lambda q: "a" * 64), project, row, text, "review"
        )
