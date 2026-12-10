"""Construction-owned registration of immutable TXT uploads and their preparation tasks."""

import hashlib
import json
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from rpb.adapters.llm import event_record
from rpb.adapters.run_tables import commands
from rpb.modules.account_config.application.ports import AccountError
from rpb.modules.construction.domain.material_identity import (
    MATERIAL_MEDIA_TYPES,
    material_format_group,
    material_suffix,
    normalized_material_title,
)

uploads = sa.table(
    "construction_txt_supplements",
    *(
        sa.column(name, sa.Uuid)
        for name in ("id", "project_id", "actor_id", "task_id", "request_id")
    ),
    *(
        sa.column(name, sa.Text)
        for name in ("command_key", "fingerprint", "digest", "filename", "signing_key")
    ),
    sa.column("content", sa.LargeBinary),
    sa.column("authority_epoch", sa.BigInteger),
    *(sa.column(name, JSONB) for name in ("supplement", "task", "events", "prepared", "decisions")),
)


def register(conn: Any, actor: UUID, project: Any, key: str, data: Any, request_id: str) -> Any:
    # Caller's transaction already holds the Project row lock and current authorization.
    if not key or not 16 <= len(key) <= 128 or not all(32 <= ord(c) <= 126 for c in key):
        raise AccountError("VALIDATION_BAD_REQUEST", 400)
    kind = data.get("kind", "material")
    submitted_source = data.get("source")
    retrieved = data.get("retrieved")
    filename = data.get("filename", "")
    title = data.get("title")
    content = data.get("content", b"")
    content_format = material_suffix(filename)
    if kind == "material" and content_format not in MATERIAL_MEDIA_TYPES:
        raise AccountError("VALIDATION_UNSUPPORTED_FORMAT", 415)
    digest = hashlib.sha256(content).hexdigest()
    # Preserve stored TXT upload and cancellation receipts across upgrades.
    basis = [kind, title, digest]
    if retrieved:
        basis.append(retrieved)
    elif kind == "paper":
        basis.extend([filename if content else None, submitted_source])
    elif content_format != "txt":
        basis.append(content_format)
    fingerprint = hashlib.sha256(json.dumps(basis).encode()).hexdigest()
    retired = conn.scalar(
        sa.select(commands.c.fingerprint).where(
            commands.c.project_id == project["id"],
            commands.c.actor_id == actor,
            commands.c.operation == "cancelled_txt_upload",
            commands.c.key == key,
        )
    )
    if retired is not None:
        if retired != fingerprint:
            raise AccountError("STATE_IDEMPOTENCY_CONFLICT", 409)
        raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
    old = (
        conn.execute(
            sa.select(
                uploads.c.fingerprint, uploads.c.supplement, uploads.c.task, uploads.c.request_id
            ).where(
                uploads.c.project_id == project["id"],
                uploads.c.actor_id == actor,
                uploads.c.command_key == key,
            )
        )
        .mappings()
        .first()
    )
    if old:
        if fingerprint != old["fingerprint"]:
            raise AccountError("STATE_IDEMPOTENCY_CONFLICT", 409)
        return {
            "value": {"supplement": old["supplement"], "task": old["task"]},
            "original_request_id": str(old["request_id"]),
            "expires_at": (
                datetime.fromisoformat(old["task"]["finished_at"]) + timedelta(hours=24)
            ).isoformat()
            if old["task"]["finished_at"]
            else None,
        }
    identity, task_id, revision = uuid4(), uuid4(), uuid4()
    now = datetime.now(UTC)
    stamp = now.isoformat().replace("+00:00", "Z")
    event = event_record("queued", revision, now)
    path = f"/api/v1/projects/{project['id']}/construction-workspace/supplements/{identity}"
    source = dict(
        source_kind="url" if submitted_source else "upload",
        supplement_id=str(identity),
        url=submitted_source["url"] if submitted_source else None,
        provider_config_ref=None,
        search_term_id=None,
        retrieved_at=stamp,
    )
    if retrieved:
        source.update(retrieved["source"], supplement_id=str(identity))
    item = dict(
        id=str(identity),
        revision=str(uuid4()),
        created_at=stamp,
        updated_at=stamp,
        kind=kind,
        source=source,
        title=title,
        **({"submitted_source": submitted_source, "metadata": None} if kind == "paper" else {}),
        content_format=None,
        metadata_candidates=[],
        resolution_status="pending",
        confirmation_status="unconfirmed",
        inclusion_status="pending",
        assigned_run_id=None,
        published_version_id=None,
        error=None,
        confirmations=[],
        document_refs=[str(uuid4())] if content else [],
        input_revision=str(uuid4()),
        selected_candidate_id=None,
        processing_basis=None,
        preparation_notices=[],
        duplicate=dict(decision="not_checked", matched_project_asset=None, reason=None),
        processing=dict(
            status="pending",
            text_source_kind=None,
            failure_reason=None,
            participates_in_knowledge=False,
        ),
    )
    decisions = {}
    if retrieved:
        decisions["retrieved_import"] = {
            k: retrieved[k] for k in ("run_id", "candidate_id", "candidate_revision")
        }
    base = "/api/v1/tasks/" + str(task_id)
    task = dict(
        task_id=str(task_id),
        attempt_id=str(uuid4()),
        operation_id="Construction.ImportRetrievedMaterial"
        if retrieved
        else "Construction.SubmitSupplement"
        if submitted_source
        else "Construction.UploadSupplement",
        project_id=str(project["id"]),
        knowledge_version_id=None,
        target=dict(type="supplement", id=str(identity)),
        status_url=base,
        events_url=base + "/events",
        cancel_url=None,
        result_refs=[],
        revision=str(revision),
        created_at=stamp,
        updated_at=stamp,
        started_at=None,
        finished_at=None,
        execution_status="queued",
        stage=None,
        business_state=None,
        waiting_items=[],
        cancel_requested_at=None,
        error=None,
        warnings=[],
        event_cursor=event["cursor"],
        partial_result_ref=None,
        target_location=dict(parent_type="project", parent_id=str(project["id"]), read_url=path),
        material_use_notices=[],
    )
    conn.execute(
        uploads.insert().values(
            id=identity,
            project_id=project["id"],
            actor_id=actor,
            task_id=task_id,
            request_id=UUID(request_id),
            authority_epoch=project["authority_epoch"],
            command_key=key,
            fingerprint=fingerprint,
            decisions=decisions,
            signing_key=secrets.token_hex(32),
            content=content,
            digest=digest,
            filename=filename,
            supplement=item,
            task=task,
            events=[event],
        )
    )
    return {
        "value": {"supplement": item, "task": task},
        "original_request_id": request_id,
        "expires_at": None,
    }


def _prepare_derived_job(
    conn: Any, identity: UUID, content_format: str
) -> tuple[str, dict[str, Any]] | None:
    from rpb.adapters.account import accounts
    from rpb.adapters.material_office import extract_office_material
    from rpb.adapters.material_pdf import extract_pdf_material
    from rpb.adapters.project import projects

    source = conn.execute(
        sa.select(uploads.c.content, uploads.c.digest)
        .select_from(
            uploads.join(projects, projects.c.id == uploads.c.project_id).join(
                accounts, accounts.c.id == uploads.c.actor_id
            )
        )
        .where(
            uploads.c.id == identity,
            uploads.c.task["execution_status"].astext == "queued",
            accounts.c.enabled.is_(True),
            projects.c.status == "active",
            projects.c.owner_id == uploads.c.actor_id,
            projects.c.authority_epoch == uploads.c.authority_epoch,
        )
    ).one_or_none()
    if source is None or hashlib.sha256(source.content).hexdigest() != source.digest:
        return None
    result = (
        extract_pdf_material(source.content)
        if content_format == "pdf"
        else extract_office_material(source.content, content_format)
    )
    return source.digest, result


def prepare_one(engine: Any) -> bool:
    """Commit local preparation and its terminal event together, retry after rollback."""
    from rpb.adapters.account import accounts
    from rpb.adapters.auth import ACCOUNT_GOVERNANCE_LOCK
    from rpb.adapters.material_derived_text import DERIVED_MATERIAL_LOCATIONS, derived_text_revision
    from rpb.adapters.material_office import OFFICE_FAILURES
    from rpb.adapters.material_pdf import PDF_MATERIAL_FAILURES
    from rpb.adapters.material_text import (
        MaterialTextError,
        prepare_material_text,
        prepare_notebook,
    )
    from rpb.adapters.project import projects

    queued = uploads.c.task["execution_status"].astext == "queued"
    with engine.begin() as conn:
        target = conn.execute(
            sa.select(
                uploads.c.id,
                uploads.c.filename,
                uploads.c.supplement["kind"].astext.label("kind"),
                uploads.c.decisions.has_key("retrieved_import").label("retrieved"),
                uploads.c.supplement["document_refs"][0].astext.label("document"),
            )
            .where(queued)
            .limit(1)
        ).first()
        if target is None:
            return False
        if target.kind == "paper":
            from rpb.adapters.paper_supplements import prepare

            return prepare(conn, engine, target.id)
        if target.retrieved and target.document is None:
            from rpb.adapters.retrieved_material_import import acquire

            return acquire(conn, engine, target.id)
        queued = sa.and_(queued, uploads.c.supplement["kind"].astext == "material")
        derived_job = None
        target_format = material_suffix(target.filename)
        prepare_derived = target_format in DERIVED_MATERIAL_LOCATIONS
        if prepare_derived:
            # The parser runs before the governance and upload row locks.
            if not conn.scalar(
                sa.select(
                    sa.func.pg_try_advisory_xact_lock(0x52504250, sa.func.hashtext(str(target.id)))
                )
            ):
                return False
            derived_job = _prepare_derived_job(conn, target.id, target_format)
        conn.execute(
            sa.text("SELECT pg_advisory_xact_lock(:key)"), {"key": ACCOUNT_GOVERNANCE_LOCK}
        )
        row = (
            conn.execute(
                sa.select(*(c for c in uploads.c if c.name != "content"))
                .where(queued, uploads.c.id == target.id)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            .mappings()
            .first()
        )
        if row is None:
            return False
        project = (
            conn.execute(
                sa.select(projects).where(projects.c.id == row["project_id"]).with_for_update()
            )
            .mappings()
            .one()
        )
        if "retrieved_import" in row["decisions"]:
            from rpb.adapters.retrieved_material_import import record_failure, require_current

            try:
                require_current(conn, row, project)
            except AccountError as exc:
                record_failure(conn, row, exc.code)
                return True
        enabled = conn.scalar(sa.select(accounts.c.enabled).where(accounts.c.id == row["actor_id"]))
        item, task = row["supplement"], row["task"]
        eligible = (
            enabled
            and project["owner_id"] == row["actor_id"]
            and project["status"] == "active"
            and project["authority_epoch"] == row["authority_epoch"]
        )
        now = datetime.now(UTC)
        stamp = now.isoformat().replace("+00:00", "Z")
        revision = uuid4()
        if not eligible:
            end = event_record("cancelled", revision, now)
            task.update(
                execution_status="cancelled",
                finished_at=stamp,
                updated_at=stamp,
                event_cursor=end["cursor"],
                revision=str(revision),
                warnings=[dict(code="execution_revoked", message="资料准备的执行资格已撤销。")],
            )
            conn.execute(
                uploads.update()
                .where(uploads.c.id == row["id"])
                .values(task=task, events=[*row["events"], end])
            )
            return True
        raw = conn.scalar(sa.select(uploads.c.content).where(uploads.c.id == row["id"]))
        failure = None
        prepared = None
        notebook = None
        locations = None
        word_layout = None
        text = ""
        content_format = material_suffix(row["filename"])
        if (
            content_format not in MATERIAL_MEDIA_TYPES
            or hashlib.sha256(raw).hexdigest() != row["digest"]
        ):
            failure = "input_changed"
        elif content_format in DERIVED_MATERIAL_LOCATIONS or prepare_derived:
            if (
                content_format != target_format
                or derived_job is None
                or derived_job[0] != row["digest"]
            ):
                failure = "input_changed"
            else:
                result = derived_job[1]
                failure = result["reason"]
                if failure is None:
                    text, locations = result["text"], result["segments"]
                    word_layout = result.get("word_layout")
        else:
            try:
                if content_format == "ipynb":
                    notebook = prepare_notebook(raw)
                    text = notebook.text
                else:
                    text = prepare_material_text(raw, content_format)
            except MaterialTextError:
                failure = "no_usable_text"
        status = "failed" if failure else "succeeded"
        start = event_record("running", uuid4(), now)
        end = event_record(status, revision, now)
        title = item["title"]
        doc = item["document_refs"][0]
        source = item["source"]
        error = None
        message = "资料准备未完成。"
        if content_format == "pdf":
            message = PDF_MATERIAL_FAILURES.get(failure or "", message)
        elif content_format in DERIVED_MATERIAL_LOCATIONS:
            message = OFFICE_FAILURES.get(failure or "", message)
        if failure:
            error = dict(
                code="STATE_OPERATION_NOT_ALLOWED"
                if failure == "input_changed"
                else "VALIDATION_FILE_UNREADABLE",
                category="state" if failure == "input_changed" else "validation",
                message=message,
                retryable=False,
                details=None,
                recovery=None,
            )
        processing_revision = uuid4()
        text_revision = None
        if not failure:
            text_revision = (
                derived_text_revision(
                    processing_revision, row["digest"], text, locations, word_layout
                )
                if locations is not None
                else str(uuid4())
            )
        basis = dict(
            processing_revision=str(processing_revision),
            input_revision=item["input_revision"],
            text_revision_id=text_revision,
            document_asset_id=doc,
            file_revision=item["input_revision"],
            confirmed_revision=None,
        )
        if not failure:
            ranges = locations or [dict(start_offset=0, end_offset=len(text), page=None)]
            prepared = dict(
                text=text,
                sha256=hashlib.sha256(text.encode()).hexdigest(),
                text_length_chars=len(text),
                text_revision_id=basis["text_revision_id"],
                document_asset_id=doc,
                file_revision=basis["file_revision"],
                mapping_revision=str(uuid4()),
                segments=[
                    dict(
                        segment_id=str(uuid4()),
                        start_offset=part["start_offset"],
                        end_offset=part["end_offset"],
                        source_locator=(
                            dict(kind="page", page_number=part["page"])
                            if part["page"] is not None
                            else dict(
                                kind="text_range",
                                start_offset=part["start_offset"],
                                end_offset=part["end_offset"],
                            )
                        ),
                    )
                    for part in ranges
                ],
            )
            if locations is not None:
                prepared[DERIVED_MATERIAL_LOCATIONS[content_format]] = locations
            if word_layout is not None:
                prepared["word_layout"] = word_layout
            if notebook is not None:
                prepared["notebook_spans"] = notebook.spans
        notices = (
            [{"reason": failure, "message": message}]
            if failure
            else ([] if title else [{"reason": "missing_title", "message": "请补充资料标题。"}])
        )
        if notebook is not None and notebook.omitted:
            notices.append(
                {
                    "reason": "notebook_non_text_omitted",
                    "message": "Notebook 已省略富媒体、附件或不支持的单元格与输出。",
                }
            )
        item.update(
            content_format=content_format,
            revision=str(uuid4()),
            updated_at=stamp,
            resolution_status=("failed" if failure else "ambiguous") if not title else "resolved",
            preparation_notices=notices,
            processing_basis=basis,
            error=error,
            processing=dict(
                status="failed" if failure else "available",
                text_source_kind=None if failure else "material_text",
                failure_reason=failure,
                participates_in_knowledge=False,
            ),
        )
        if not failure:
            item["metadata_candidates"] = [
                dict(
                    id=str(uuid4()),
                    metadata=dict(
                        title=title, content_format=content_format, primary_source=source
                    ),
                    extraction_source="file",
                    conflicts=[],
                    requires_confirmation=True,
                    assessment=dict(
                        confidence=None,
                        missing_fields=[] if title else ["title"],
                        evidence=[
                            dict(
                                field="content_format",
                                source=source,
                                document_asset_id=doc,
                                file_revision=item["input_revision"],
                                text_revision_id=None,
                                locator=None,
                            )
                        ],
                    ),
                )
            ]
        task.update(
            execution_status=status,
            revision=str(revision),
            event_cursor=end["cursor"],
            started_at=stamp,
            finished_at=stamp,
            updated_at=stamp,
            error=error,
            result_refs=[
                dict(type="supplement", id=item["id"], url=task["target_location"]["read_url"])
            ],
        )
        conn.execute(
            uploads.update()
            .where(uploads.c.id == row["id"])
            .values(
                supplement=item, prepared=prepared, task=task, events=[*row["events"], start, end]
            )
        )
        return True


def read_file(conn: Any, project: UUID, supplement: UUID, document: UUID, *, download: bool) -> Any:
    match = (
        uploads.c.project_id == project,
        uploads.c.id == supplement,
        uploads.c.supplement["document_refs"][0].astext == str(document),
    )
    row = (
        conn.execute(
            sa.select(
                uploads.c.digest,
                uploads.c.filename,
                sa.func.octet_length(uploads.c.content).label("size"),
            ).where(*match)
        )
        .mappings()
        .first()
    )
    if row is None:
        raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
    if not row["size"]:
        raise AccountError("STORAGE_FILE_UNAVAILABLE", 410)
    content_format = material_suffix(row["filename"])
    media_type = MATERIAL_MEDIA_TYPES.get(content_format)
    if not media_type:
        raise AccountError("STORAGE_FILE_UNAVAILABLE", 410)
    kind = conn.scalar(sa.select(uploads.c.supplement["kind"].astext).where(*match))
    filename = f"{kind}-{document}.{content_format}"
    if download:
        raw = conn.scalar(sa.select(uploads.c.content).where(*match))
        if raw is None or hashlib.sha256(raw).hexdigest() != row["digest"]:
            raise AccountError("STORAGE_FILE_UNAVAILABLE", 410)
        return filename, media_type, raw
    return dict(
        document_asset_id=str(document),
        scope=dict(type="supplement", id=str(supplement), run_id=None),
        filename=filename,
        media_type=media_type,
        size_bytes=row["size"],
        download_url=f"/api/v1/projects/{project}/construction-workspace/supplements/{supplement}/files/{document}/download",
    )


def listing(
    conn: Any, project: UUID, actor: UUID, size: int, cursor: str | None, kind: str | None = None
) -> Any:
    """Keyset pagination over upload metadata; neither file bytes nor prepared text are loaded."""
    import hmac
    import time

    created = uploads.c.supplement["created_at"].astext
    query = sa.select(uploads.c.id, uploads.c.supplement, uploads.c.signing_key).where(
        uploads.c.project_id == project
    )
    scope = f"list_supplements:{project}:{actor}"
    if kind is not None:
        query = query.where(uploads.c.supplement["kind"].astext == kind)
        scope += f":{kind}"
    if cursor:
        try:
            identity, expiry, signature = cursor.split(".")
            boundary = conn.execute(
                sa.select(created, uploads.c.signing_key).where(
                    uploads.c.project_id == project, uploads.c.id == UUID(identity)
                )
            ).first()
            if not boundary or not hmac.compare_digest(
                signature,
                hmac.digest(
                    boundary[1].encode(), f"{scope}:{identity}:{expiry}".encode(), "sha256"
                ).hex(),
            ):
                raise ValueError("scope")
            if int(expiry) <= time.time():
                raise AccountError("VALIDATION_CURSOR_EXPIRED", 400)
            query = query.where(sa.tuple_(created, uploads.c.id) > (boundary[0], UUID(identity)))
        except ValueError, TypeError:
            raise AccountError("VALIDATION_CURSOR_MISMATCH", 400) from None
    rows = conn.execute(query.order_by(created, uploads.c.id).limit(size + 1)).mappings().all()
    next_cursor = None
    if len(rows) > size:
        last = rows[size - 1]
        expiry = int(time.time()) + 3600
        signature = hmac.digest(
            last["signing_key"].encode(), f"{scope}:{last['id']}:{expiry}".encode(), "sha256"
        ).hex()
        next_cursor = f"{last['id']}.{expiry}.{signature}"
    return {"items": [r["supplement"] for r in rows[:size]], "next_cursor": next_cursor}


candidate_sources = sa.table(
    "material_candidate_sources",
    *(
        sa.column(name, sa.Uuid)
        for name in (
            "project_id",
            "asset_id",
            "supplement_id",
            "input_revision",
            "document_asset_id",
        )
    ),
)


def record_candidate_source(conn, project, source):
    from sqlalchemy.dialects.postgresql import insert

    conn.execute(
        insert(candidate_sources)
        .values(
            project_id=project,
            **{
                key: UUID(source[key])
                for key in ("asset_id", "supplement_id", "input_revision", "document_asset_id")
            },
        )
        .on_conflict_do_nothing()
    )


class PublishedMaterialMatch(AccountError):
    def __init__(self, project, matches):
        super().__init__(
            "STATE_OPERATION_NOT_ALLOWED",
            409,
            details={
                "reason": "material_already_published",
                "message": "当前知识版本已包含这份资料。如需重新导入，请先移除已有资料。",
            },
        )
        self.project = project
        self.matches = matches

    def record(self, conn):
        for match in self.matches:
            record_candidate_source(conn, self.project, match)


def selected_rows(
    conn: Any, project: UUID, selected: list[str], expected_revisions: list[str] | None = None
) -> list[Any]:
    identities = [UUID(identity) for identity in selected]
    if len(set(identities)) != len(identities):
        raise AccountError("VALIDATION_FIELD_INVALID", 422)
    rows = (
        conn.execute(
            sa.select(uploads.c.id, uploads.c.supplement, uploads.c.digest)
            .where(uploads.c.project_id == project, uploads.c.id.in_(identities))
            .order_by(uploads.c.id)
            .with_for_update()
        )
        .mappings()
        .all()
    )
    by_id = {row["id"]: row for row in rows}
    if len(rows) != len(identities):
        raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
    ordered = [by_id[identity] for identity in identities]
    for row in ordered:
        item = row["supplement"]
        if item["confirmation_status"] != "confirmed" or item["inclusion_status"] != "pending":
            raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
    if expected_revisions is not None and expected_revisions != [
        row["supplement"]["confirmed_revision"] for row in ordered
    ]:
        raise AccountError("STATE_REVISION_CONFLICT", 412)
    materials = [row for row in ordered if row["supplement"]["kind"] == "material"]
    if not materials:
        return ordered
    from rpb.adapters.material_reimport import active_materials, reimport_target, removed_materials

    active = active_materials(conn, project)
    titles = {
        (material_format_group(r.format), normalized_material_title(r.title)): str(r.asset_id)
        for r in active
    }
    matches = []
    for row in materials:
        item = row["supplement"]
        key = normalized_material_title(item["title"])
        asset = titles.get((material_format_group(item["content_format"]), key))
        if key and asset:
            if item.get("confirmed_reimport"):
                raise AccountError("STATE_CONFIRMATION_STALE", 409)
            matches.append(
                dict(
                    asset_id=asset,
                    supplement_id=item["id"],
                    input_revision=item["input_revision"],
                    document_asset_id=item["document_refs"][0],
                )
            )
    if matches:
        raise PublishedMaterialMatch(project, matches)
    retired = removed_materials(conn, project, active)
    target_keys = {}
    group_targets = {}
    for row in materials:
        item = row["supplement"]
        target = reimport_target(item, retired)
        if target != item.get("confirmed_reimport"):
            raise AccountError("STATE_CONFIRMATION_STALE", 409)
        key = (
            material_format_group(item["content_format"]),
            normalized_material_title(item["title"]),
        )
        asset = target["asset_id"] if target else None
        if group_targets.setdefault(key, asset) != asset or (
            asset and target_keys.setdefault(asset, key) != key
        ):
            raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
    return ordered


def freeze_selected(conn: Any, run: Any, selected: list[str]) -> list[dict[str, Any]]:
    """Pin the same confirmed revisions accepted when this Run was queued."""
    rows = selected_rows(
        conn, UUID(run["project_id"]), selected, run.get("accepted_supplement_revisions")
    )
    return freeze_material_rows(conn, run, rows)


def freeze_material_rows(conn: Any, run: Any, rows: list[Any]) -> list[dict[str, Any]]:
    """Claim prepared material originals from the locked, validated selection."""
    rows = [row for row in rows if row["supplement"]["kind"] == "material"]
    pins = []
    for row in rows:
        identity = row["id"]
        item = row["supplement"]
        basis = item["processing_basis"]
        pins.append(
            dict(
                supplement_id=str(identity),
                confirmed_revision=item["confirmed_revision"],
                supplement_revision=item["revision"],
                input_revision=item["input_revision"],
                title=item["title"],
                content_format=item["content_format"],
                processing=item["processing"],
                processing_basis=basis,
                document_digest=row["digest"],
                **(
                    {"reimport": item["confirmed_reimport"]}
                    if item.get("confirmed_reimport")
                    else {}
                ),
            )
        )
    for row in rows:
        item = dict(
            row["supplement"],
            inclusion_status="processing",
            assigned_run_id=run["id"],
            revision=str(uuid4()),
            updated_at=datetime.now(UTC).isoformat(),
        )
        conn.execute(uploads.update().where(uploads.c.id == row["id"]).values(supplement=item))
    return pins


def discard_cancelled_selection(conn: Any, run: Any) -> None:
    """Delete private upload bytes and their registration in the cancellation transaction."""
    selected = list(run.get("request", {}).get("supplement_ids", []))
    selected.extend(pin["supplement_id"] for pin in run.get("frozen_supplements", []))
    selected.extend(run.get("retrieved_imports", {}).values())
    if not selected:
        return
    project = UUID(run["project_id"])
    identity = UUID(run["id"])
    record = uploads.c.supplement
    removed = (
        conn.execute(
            uploads.delete()
            .where(
                uploads.c.project_id == project,
                uploads.c.id.in_([UUID(value) for value in selected]),
                record["published_version_id"].astext.is_(None),
                record["kind"].astext == "material",
                sa.or_(
                    sa.and_(
                        record["inclusion_status"].astext == "processing",
                        record["assigned_run_id"].astext == str(identity),
                    ),
                    sa.and_(
                        record["inclusion_status"].astext == "pending",
                        record["assigned_run_id"].astext.is_(None),
                    ),
                ),
            )
            .returning(
                uploads.c.actor_id,
                uploads.c.command_key,
                uploads.c.fingerprint,
                uploads.c.supplement["document_refs"][0].astext.label("document_id"),
            )
        )
        .mappings()
        .all()
    )
    if removed:
        from rpb.adapters.search_terms import load, save

        scope = {"id": project}
        state = load(conn, scope)
        registered = {row["document_id"] for row in removed} & state["sources"].keys()
        if registered:
            for document in registered:
                del state["sources"][document]
            save(conn, scope, state)
    for row in removed:
        conn.execute(
            commands.insert().values(
                project_id=project,
                actor_id=row["actor_id"],
                key=row["command_key"],
                operation="cancelled_txt_upload",
                fingerprint=row["fingerprint"],
                payload={},
            )
        )


def release_unused_materials(conn: Any, run: Any) -> None:
    """Return unpublished, unconsumed sources to the Project's pending queue."""
    selected = [UUID(pin["supplement_id"]) for pin in run.get("frozen_supplements", [])]
    if not selected:
        return
    project = UUID(run["project_id"])
    item = uploads.c.supplement
    rows = conn.execute(
        sa.select(uploads.c.id, item)
        .where(
            uploads.c.project_id == project,
            uploads.c.id.in_(selected),
            item["kind"].astext == "material",
            item["assigned_run_id"].astext == run["id"],
            item["inclusion_status"].astext == "processing",
            item["published_version_id"].astext.is_(None),
        )
        .order_by(uploads.c.id)
        .with_for_update()
    ).all()
    for identity, supplement in rows:
        supplement.update(
            inclusion_status="pending",
            assigned_run_id=None,
            revision=str(uuid4()),
            updated_at=datetime.now(UTC).isoformat(),
        )
        conn.execute(
            uploads.update()
            .where(uploads.c.project_id == project, uploads.c.id == identity)
            .values(supplement=supplement)
        )
