"""Record a build failure without rereading data whose policy may have changed."""

import copy
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import sqlalchemy as sa

from rpb.adapters.auth import ACCOUNT_GOVERNANCE_LOCK
from rpb.adapters.construction_slots import is_current
from rpb.adapters.llm_provider import ProviderFailure
from rpb.adapters.project import projects
from rpb.adapters.run_tables import runs, slots
from rpb.modules.account_config.application.ports import AccountError


class BuildClaimChanged(AccountError):
    """The caller no longer owns this build result or its failure transition."""

    def __init__(self) -> None:
        super().__init__("STATE_OPERATION_NOT_ALLOWED", 409)


def require_publication_claim(run: Any, claim_id: str | None) -> None:
    claim = run.get("publication_claim")
    if claim != ({"id": claim_id, "state": "running"} if claim_id else None):
        raise BuildClaimChanged()


def record_failure(
    store: Any,
    actor: UUID,
    project_id: UUID,
    run_id: UUID,
    attempt_id: UUID,
    claim_key: str,
    claim_id: str,
    failure: BaseException,
    expected_claim: dict[str, Any] | None = None,
    publication_claim_id: str | None = None,
) -> None:
    from rpb.adapters.runs import persist, transition

    with store.account.engine.begin() as conn:
        conn.execute(
            sa.text("SELECT pg_advisory_xact_lock(:key)"), {"key": ACCOUNT_GOVERNANCE_LOCK}
        )
        project = (
            conn.execute(sa.select(projects).where(projects.c.id == project_id).with_for_update())
            .mappings()
            .one_or_none()
        )
        conn.execute(
            sa.select(slots.c.project_id).where(slots.c.project_id == project_id).with_for_update()
        ).first()
        row = conn.execute(
            sa.select(runs.c.payload)
            .where(
                runs.c.id == run_id,
                runs.c.project_id == project_id,
            )
            .with_for_update()
        ).first()
        if row is None:
            return
        run = copy.deepcopy(row[0])
        if publication_claim_id is not None:
            require_publication_claim(run, publication_claim_id)
        claim = run.get(claim_key) or {}
        if expected_claim is not None and claim != expected_claim:
            raise BuildClaimChanged()
        if not (
            run["status"] == "running"
            and run["owner_id"] == str(actor)
            and run["attempt_id"] == str(attempt_id)
            and claim.get("id") == claim_id
            and claim.get("state") == "running"
            and is_current(conn, run)
        ):
            return
        if (
            project is None
            or project["status"] != "active"
            or project["authority_epoch"] != run["authority_epoch"]
            or not store.terms.llm.permitted_actor(conn, actor)
        ):
            transition(run, "cancelled", "PERMISSION_RESOURCE_UNAVAILABLE")
        elif datetime.fromisoformat(run["lease_until"]) <= datetime.now(UTC):
            claim.update(state="unknown", error="PROVIDER_RESULT_UNKNOWN")
            if publication_claim_id is not None:
                run["publication_claim"].update(state="unknown", error=claim["error"])
            transition(run, "running", "PROVIDER_RESULT_UNKNOWN")
        else:
            if (
                run.get("ingestion_confirmation", {}).get("verify_existing")
                and run["candidate_version"]["state"] == "ready_to_publish"
            ):
                run["candidate_version"]["state"] = "preparing"
            fallback = claim_key.removesuffix("_build_claim").upper() + "_BUILD_FAILED"
            public_code = (
                failure.code
                if isinstance(failure, (AccountError, ProviderFailure))
                else "PROVIDER_RESPONSE_INVALID"
            )
            claim.update(
                state="failed",
                error=(
                    failure.code
                    if isinstance(failure, (AccountError, ProviderFailure))
                    else fallback
                ),
            )
            if publication_claim_id is not None:
                run["publication_claim"].update(state="failed", error=claim["error"])
            report = getattr(failure, "graph_validation_report", None)
            if claim_key == "graph_build_claim" and report is not None:
                claim["validation_chunk_id"] = getattr(failure, "graph_validation_chunk_id", None)
                claim["validation_report"] = {
                    key: copy.deepcopy(value) for key, value in report.items() if key != "proposal"
                }
            table_review = getattr(failure, "table_structure_review", None)
            if claim_key == "vector_build_claim" and table_review is not None:
                run["table_structure_review"] = copy.deepcopy(table_review)
            transition(run, "failed", public_code)
        persist(conn, run)
