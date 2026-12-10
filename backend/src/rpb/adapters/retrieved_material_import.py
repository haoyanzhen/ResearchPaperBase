"""Import an explicitly selected Catalog lead without trusting client-supplied URLs."""

import hashlib
import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import sqlalchemy as sa

from rpb.adapters import source_tables, system_source_tables, txt_supplements
from rpb.adapters.account import accounts
from rpb.adapters.auth import ACCOUNT_GOVERNANCE_LOCK
from rpb.adapters.construction_append import source_key
from rpb.adapters.llm import event_record, public_error, require_revision
from rpb.adapters.llm_provider import HTTPProvider, ProviderFailure
from rpb.adapters.material_text import validate_material_upload
from rpb.adapters.pdf_processing import download_public_file
from rpb.adapters.project import projects
from rpb.adapters.run_tables import runs, slots
from rpb.modules.account_config.application.ports import AccountError
from rpb.modules.construction.domain.material_identity import P0_MATERIAL_SUFFIXES

uploads = txt_supplements.uploads


def lead(run: Any, candidate_id: str) -> Any:
    if run["status"] != "waiting_user" or run["phase"] != "screening":
        raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
    item = next((c for c in run.get("retrieved_materials", []) if c["id"] == candidate_id), None)
    if item is None:
        raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
    if (
        item["availability"] != "download_hint"
        or item["content_format"] not in P0_MATERIAL_SUFFIXES
        or not item["source"]["url"]
        or (item.get("deduplication") or {}).get("state") not in {None, "distinct"}
    ):
        raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
    return item


def require_catalog(conn: Any, run: Any, item: Any) -> None:
    ref = item["source"]["provider_config_ref"]
    config = run["source_configs"][source_key(ref)]["config"]
    table = source_tables.configs if ref["source"] == "user" else system_source_tables.configs
    row = (
        conn.execute(
            sa.select(table).where(table.c.id == UUID(ref["config_id"]), table.c.deleted.is_(False))
        )
        .mappings()
        .one_or_none()
    )
    if (
        row is None
        or (ref["source"] == "user" and str(row["owner_id"]) != run["owner_id"])
        or not row["data"]["enabled"]
        or config["provider"] != "ckan"
        or any(config[k] != row["data"][k] for k in ("provider", "base_url", "access_mode"))
    ):
        raise AccountError("CONFIG_CONNECTION_FAILED", 409)


def queue(conn: Any, run: Any, actor: UUID, project: Any, body: Any, request_id: str) -> Any:
    if set(body) != {"run_id", "candidate_id", "expected_revision", "explicit_confirmation"} or (
        body["explicit_confirmation"] is not True
    ):
        raise AccountError("VALIDATION_FIELD_INVALID", 422)
    item = lead(run, body["candidate_id"])
    if run["input_snapshot"].get("graph_mode") == "rebuild" or run.get("frozen_supplements"):
        raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
    require_revision(item["revision"], body["expected_revision"])
    require_catalog(conn, run, item)
    selection = {
        "run_id": run["id"],
        "candidate_id": item["id"],
        "candidate_revision": item["revision"],
    }
    # Same candidate revision resolves to the same import even under a different request key.
    key = (
        "catalog:"
        + hashlib.sha256((run["id"] + item["id"] + item["revision"]).encode()).hexdigest()
    )
    registered = txt_supplements.register(
        conn,
        actor,
        project,
        key,
        {
            "kind": "material",
            "title": (item["title"] or "")[:500] or None,
            "filename": "catalog-material." + item["content_format"],
            "retrieved": {**selection, "source": item["source"]},
        },
        request_id,
    )["value"]
    selected = run.setdefault("retrieved_imports", {})
    if selected.get(item["id"]) != registered["supplement"]["id"]:
        selected[item["id"]] = registered["supplement"]["id"]
        run["waiting"]["revision"] = str(uuid4())
    return {"supplement_id": registered["supplement"]["id"], "task": registered["task"]}


def selections(conn: Any, run: Any) -> dict[str, Any]:
    imported = run.get("retrieved_imports", {})
    if not imported:
        return {}
    rows = dict(
        conn.execute(
            sa.select(uploads.c.id, uploads.c.supplement).where(
                uploads.c.project_id == UUID(run["project_id"]),
                uploads.c.id.in_([UUID(supplement) for supplement in imported.values()]),
            )
        ).all()
    )
    return {identity: rows.get(UUID(supplement)) for identity, supplement in imported.items()}


def screening_digest(conn: Any, run: Any) -> str:
    scope = [
        (candidate, item["id"], item["revision"], item.get("confirmed_revision"))
        if item is not None
        else (candidate, None)
        for candidate, item in sorted(selections(conn, run).items())
    ]
    return hashlib.sha256(json.dumps(scope).encode()).hexdigest()


def freeze(conn: Any, run: Any) -> None:
    ready = []
    failures = {}
    for identity, item in selections(conn, run).items():
        if item is None or item["processing"]["status"] == "failed":
            failures[identity] = (
                item["processing"]["failure_reason"] if item else "source_unavailable"
            )
            continue
        if item["confirmation_status"] != "confirmed":
            raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
        require_catalog(conn, run, lead(run, identity))
        ready.append(item["id"])
    existing = {pin["supplement_id"] for pin in run.get("frozen_supplements", [])}
    if existing and existing != set(ready):
        raise AccountError("STATE_REVISION_CONFLICT", 412)
    if ready and not existing:
        rows = txt_supplements.selected_rows(conn, UUID(run["project_id"]), ready)
        run["frozen_supplements"] = txt_supplements.freeze_material_rows(conn, run, rows)
        from rpb.adapters.material_candidates import group_inputs

        run["material_candidates"] = group_inputs(conn, run)
    run["retrieved_import_failures"] = failures
    run["confirmed_retrieved_materials"] = [
        candidate
        for candidate, supplement in run.get("retrieved_imports", {}).items()
        if supplement in ready
    ]


def require_current(current: Any, row: Any, project: Any) -> None:
    pinned = row["decisions"]["retrieved_import"]
    identity = row["id"]
    run = current.scalar(
        sa.select(runs.c.payload).where(
            runs.c.project_id == project["id"], runs.c.id == UUID(pinned["run_id"])
        )
    )
    occupied = current.scalar(
        sa.select(slots.c.occupant_run_id).where(slots.c.project_id == project["id"])
    )
    enabled = current.scalar(sa.select(accounts.c.enabled).where(accounts.c.id == row["actor_id"]))
    if (
        not enabled
        or project["status"] != "active"
        or project["owner_id"] != row["actor_id"]
        or project["authority_epoch"] != row["authority_epoch"]
        or run is None
        or run["authority_epoch"] != row["authority_epoch"]
        or occupied != UUID(pinned["run_id"])
        or run.get("retrieved_imports", {}).get(pinned["candidate_id"]) != str(identity)
    ):
        raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
    candidate = lead(run, pinned["candidate_id"])
    require_revision(candidate["revision"], pinned["candidate_revision"])
    if candidate["source"] | {"supplement_id": str(identity)} != row["supplement"]["source"]:
        raise AccountError("STATE_REVISION_CONFLICT", 412)
    require_catalog(current, run, candidate)


def record_failure(conn: Any, row: Any, code: str) -> None:
    identity = row["id"]
    item, task = row["supplement"], row["task"]
    stamp = datetime.now(UTC)
    revision = uuid4()
    event = event_record("failed", revision, stamp)
    error = public_error(code) | {
        "message": "检索资料获取失败，请检查来源或重新检索。",
    }
    item.update(
        document_refs=[],
        revision=str(uuid4()),
        updated_at=stamp.isoformat(),
        resolution_status="failed",
        error=error,
        processing=item["processing"]
        | {"status": "failed", "failure_reason": "source_unavailable"},
        preparation_notices=[{"reason": code, "message": error["message"]}],
    )
    task.update(
        execution_status="failed",
        revision=str(revision),
        error=error,
        updated_at=stamp.isoformat(),
        finished_at=stamp.isoformat(),
        event_cursor=event["cursor"],
    )
    conn.execute(
        uploads.update()
        .where(uploads.c.id == identity)
        .values(
            supplement=item,
            task=task,
            events=[*row["events"], event],
            content=b"",
            digest=hashlib.sha256(b"").hexdigest(),
        )
    )


def acquire(conn: Any, engine: Any, identity: UUID) -> bool:
    if not conn.scalar(
        sa.select(sa.func.pg_try_advisory_xact_lock(0x52504250, sa.func.hashtext(str(identity))))
    ):
        return False
    row = (
        conn.execute(
            sa.select(uploads).where(
                uploads.c.id == identity,
                uploads.c.task["execution_status"].astext == "queued",
                uploads.c.supplement["document_refs"][0].astext.is_(None),
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        return False

    def permit(current: Any) -> None:
        current.execute(
            sa.text("SELECT pg_advisory_xact_lock(:key)"), {"key": ACCOUNT_GOVERNANCE_LOCK}
        )
        project = (
            current.execute(
                sa.select(projects).where(projects.c.id == row["project_id"]).with_for_update()
            )
            .mappings()
            .one()
        )
        require_current(current, row, project)

    @contextmanager
    def dispatch() -> Iterator[None]:
        with engine.begin() as current:
            permit(current)
            yield

    item = row["supplement"]
    try:
        with dispatch():
            pass
        raw = download_public_file(
            HTTPProvider(), item["source"]["url"], dispatch, response_format="material_file"
        )
        validate_material_upload("material", row["filename"], raw)
        permit(conn)
    except (AccountError, ProviderFailure) as exc:
        record_failure(conn, row, exc.code)
        return True
    item.update(document_refs=[str(uuid4())])
    conn.execute(
        uploads.update()
        .where(uploads.c.id == identity)
        .values(
            supplement=item,
            content=raw,
            digest=hashlib.sha256(raw).hexdigest(),
        )
    )
    return True
