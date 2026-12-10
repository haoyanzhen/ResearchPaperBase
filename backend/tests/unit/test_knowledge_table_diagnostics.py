import json
from contextlib import contextmanager
from types import SimpleNamespace
from uuid import uuid4

from rpb.adapters import knowledge_table_diagnostics as module
from rpb.modules.knowledge.domain.table_review import TableReviewRequired


def test_total_audit_budget_reserves_fallback_for_remaining_assets(monkeypatch):
    # No matching PDF: isolate the aggregate budget rule from persistence.
    @contextmanager
    def connect():
        yield SimpleNamespace(
            execute=lambda query: SimpleNamespace(
                mappings=lambda: SimpleNamespace(one_or_none=lambda: None)
            )
        )

    @contextmanager
    def permit():
        yield

    store = SimpleNamespace(account=SimpleNamespace(engine=SimpleNamespace(connect=connect)))
    materials = [
        dict(
            identity=dict(asset_id=str(i), asset_revision=str(uuid4())),
            object=dict(material_revision_id=None),
        )
        for i in range(4)
    ]
    review = TableReviewRequired([dict(asset_id=str(i)) for i in range(4)])
    monkeypatch.setattr(module, "AUDIT_LIMIT", 500)
    module.enrich_pending_review(
        store, None, uuid4(), uuid4(), uuid4(), {}, materials, review, permit
    )
    reports = [x["layout_source"] for x in review.table_structure_review["assets"]]
    assert sum(len(json.dumps(r, ensure_ascii=False).encode()) for r in reports) <= 500
    assert all(r["publication_allowed"] is False for r in reports)


def test_insufficient_minimum_audit_budget_never_dispatches(monkeypatch):
    review = TableReviewRequired([dict(asset_id="a"), dict(asset_id="b")])
    monkeypatch.setattr(module, "AUDIT_LIMIT", 1)
    module.enrich_pending_review(None, None, None, None, None, {}, [], review, None)
    assert review.table_structure_review["layout_source_status"] == "diagnostic_budget_exceeded"
    assert all("layout_source" not in x for x in review.table_structure_review["assets"])
