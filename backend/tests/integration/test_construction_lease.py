# ruff: noqa: F811
"""New construction attempts have one hour; persisted deadlines remain authoritative."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
import sqlalchemy as sa
from test_ingestion_preview import accepted_vector_run  # noqa: F401
from test_search_terms import subject  # noqa: F401

from rpb.adapters import knowledge_object_stage, knowledge_paper_stage
from rpb.adapters.knowledge_paper_tables import object_build_pins
from rpb.adapters.knowledge_tables import versions
from rpb.adapters.run_tables import runs, slots
from rpb.adapters.runs import persist
from rpb.modules.account_config.application.ports import AccountError


@pytest.mark.parametrize("elapsed", [31, 59, 60, 61])
@pytest.mark.parametrize("legacy", [False, True])
def test_fixed_build_lease_and_persisted_deadline(
    subject, accepted_vector_run, tmp_path, monkeypatch, elapsed, legacy
):
    _, _, _, app, engine, _ = subject
    actor, project, identity, accepted = accepted_vector_run
    deadline = datetime.fromisoformat(accepted["lease_until"])
    accepted_at = datetime.fromisoformat(accepted["ingestion_confirmation"]["at"])
    assert abs((deadline - accepted_at).total_seconds() - 3600) < 1
    start = deadline - timedelta(hours=1)
    if legacy:
        accepted["lease_until"] = (start + timedelta(minutes=30)).isoformat()
        with engine.begin() as conn:
            persist(conn, accepted)
    with engine.connect() as conn:
        slot_before = dict(conn.execute(sa.select(slots)).mappings().one())

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return (start + timedelta(minutes=elapsed)).astimezone(tz or UTC)

    monkeypatch.setattr(knowledge_paper_stage, "datetime", Clock)
    monkeypatch.setattr(knowledge_object_stage, "datetime", Clock)
    args = (
        app.state.run_store,
        tmp_path,
        actor,
        project,
        identity,
        UUID(accepted["attempt_id"]),
        UUID(accepted["candidates"][0]["id"]),
    )
    if not legacy and elapsed < 60:
        staged = knowledge_object_stage.stage_objects(*args)
        assert len(staged) == 1
        with engine.connect() as conn:
            knowledge_object_stage.require_build_protection(
                conn,
                project,
                UUID(staged[0]["object_id"]),
                identity,
                UUID(accepted["attempt_id"]),
                accepted["slot_epoch"],
                accepted["lease_until"],
            )
    else:
        with pytest.raises(AccountError, match="STATE_OPERATION_NOT_ALLOWED"):
            knowledge_object_stage.stage_objects(*args)
        with engine.connect() as conn:
            assert conn.scalar(sa.select(sa.func.count()).select_from(object_build_pins)) == 0
    with engine.connect() as conn:
        saved = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == identity))
        assert saved["lease_until"] == accepted["lease_until"]
        assert saved["attempt_id"] == accepted["attempt_id"]
        assert dict(conn.execute(sa.select(slots)).mappings().one()) == slot_before
        assert conn.scalar(sa.select(sa.func.count()).select_from(versions)) == 0
