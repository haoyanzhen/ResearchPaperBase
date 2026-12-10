"""Build an isolated vector view for confirmed papers and compatible retained members."""

import copy
import hashlib
from collections.abc import Callable
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.knowledge_baseline_papers import content_digest
from rpb.adapters.knowledge_build_failure import (
    BuildClaimChanged,
    record_failure,
    require_publication_claim,
)
from rpb.adapters.knowledge_build_tables import (
    chunks,
    embeddings,
    profiles,
    vector_members,
    vector_views,
)
from rpb.adapters.knowledge_material_stage import build_candidate
from rpb.adapters.knowledge_object_stage import require_build_protection, stage_objects
from rpb.adapters.knowledge_paper_stage import locked_build_run
from rpb.adapters.knowledge_paper_tables import objects as paper_objects
from rpb.adapters.knowledge_rebuild import rebuild_requested, retained_materials
from rpb.adapters.knowledge_table_diagnostics import enrich_pending_review
from rpb.adapters.knowledge_table_pipeline import resolve_build_tables
from rpb.adapters.knowledge_table_storage import store_table_manifest
from rpb.adapters.knowledge_vector_baseline import BaselineVectors, read_baseline_vectors
from rpb.adapters.knowledge_vector_seal import seal_vector_view, verify_vector_view
from rpb.adapters.knowledge_word_table_source import resolve_word_tables
from rpb.adapters.local_embeddings import valid_profile
from rpb.adapters.run_tables import runs
from rpb.adapters.search_terms import allowed, classification, load, policy_view
from rpb.modules.account_config.application.ports import AccountError
from rpb.modules.construction.domain.material_identity import WORD_MATERIAL_TYPES
from rpb.modules.knowledge.domain.chunking import split_text
from rpb.modules.knowledge.domain.mention_correction import ALL_KINDS_POLICY as CORRECTION_POLICY
from rpb.modules.knowledge.domain.table_build_plan import plan_table_build
from rpb.modules.knowledge.domain.table_fragments import TableFragment
from rpb.modules.knowledge.domain.table_manifest import freeze_manifest
from rpb.modules.knowledge.domain.table_notes import TableEvidenceRange
from rpb.modules.knowledge.domain.table_review import (
    TableReviewRequired,
    require_no_unverified_tables,
)


def vector_build_profile(
    run: Any, embedding: Any, *, table_verifier: str | None = None
) -> dict[str, Any]:
    snapshot = run["config_snapshot"]
    result = {
        "embedding": copy.deepcopy(embedding),
        "embedding_profile_id": embedding["profile_id"],
        "chunker_revision": "paragraph-token-table-v3"
        if table_verifier
        else "paragraph-token-table-gate-v2",
        "extractor_schema_revision": "entity-mentions-structures-v2"
        if table_verifier
        else "entity-mentions-v2",
        "extractor_prompt_revision": "single-slice-mentions-prompt-v3",
        "extractor_name_boundary_revision": "exact-name-boundary-v1",
        "extractor_entity_mentions_revision": "entity-mentions-v2",
        "extractor_mention_limits": {"entities": 100, "mentions": 500, "claims": 200},
        "scientific_assertion_revision": "direct-clause-v1",
        "entity_identity_revision": "proposal-local-identity-v1",
        "extractor_correction_policy": copy.deepcopy(CORRECTION_POLICY),
        "extractor_config_digest": content_digest(
            {
                "model": snapshot["model_selection"],
                "revision": snapshot["config_revision"],
                "config": run["model_config"],
            }
        ),
        "graph_rules_revision": "paper-chunk-mentions-structures-v2"
        if table_verifier
        else "paper-chunk-mentions-v2",
        "lexical_revision": "initial-lexical-v1",
    }
    strategy = snapshot.get("graph_extraction_strategy")
    if strategy in ("evidence-first-v1", "evidence-first-v2"):
        result["extractor_prompt_revision"] = "single-slice-" + strategy
        result["graph_extraction_strategy"] = strategy
    if table_verifier:
        result["table_verifier_revision"] = table_verifier
    return result


def build_vector_view(
    store: Any,
    file_root: Path,
    actor: UUID,
    project_id: UUID,
    run_id: UUID,
    attempt_id: UUID,
    port_factory: Callable[..., Any],
    *,
    publication_claim_id: str | None = None,
    table_source: Any = None,
) -> dict[str, Any]:
    """Construct only isolated artifacts, with rechecks at every dispatch and commit."""
    files = ImmutableFileStore(file_root)
    source_revision = table_source.revision if table_source is not None else None
    with store.account.engine.connect() as conn:
        initial = conn.scalar(
            sa.select(runs.c.payload).where(
                runs.c.id == run_id, runs.c.project_id == project_id, runs.c.owner_id == actor
            )
        )
    snapshot = initial.get("input_snapshot") if initial else None
    if (
        not isinstance(snapshot, dict)
        or "base_knowledge_version_id" not in snapshot
        or (
            snapshot["base_knowledge_version_id"] is not None
            and not (snapshot.get("mode") == "revision_only" and snapshot.get("supplement_ids"))
            and snapshot.get("graph_mode") not in {"incremental", "rebuild"}
        )
    ):
        raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
    preview = (initial.get("ingestion_confirmation") or {}).get("preview", {})
    selected = preview.get("valid_papers", []) + preview.get("valid_materials", [])
    rebuild = rebuild_requested(initial)
    if not selected and not rebuild:
        raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
    for candidate in selected:
        stage_objects(
            store,
            file_root,
            actor,
            project_id,
            run_id,
            attempt_id,
            UUID(candidate),
            publication_claim_id=publication_claim_id,
        )

    base_id = snapshot["base_knowledge_version_id"]
    baseline: BaselineVectors | None = None

    def current(conn: Any, *, verify_baseline: bool = False) -> tuple[Any, list[Any], str]:
        nonlocal baseline
        if rebuild and not selected:
            locked_build_run(conn, store, actor, project_id, run_id, attempt_id)
        identities = []
        for candidate in selected:
            identities.append(
                build_candidate(
                    conn, store, actor, project_id, run_id, attempt_id, initial, candidate
                )
            )
        run = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == run_id))
        if publication_claim_id is not None:
            require_publication_claim(run, publication_claim_id)
        if run["ingestion_confirmation"]["preview"] != preview:
            raise AccountError("STATE_REVISION_CONFLICT", 409)
        project = store.terms.project(conn, actor, project_id, write=True)
        state = load(conn, project)
        materials: list[Any] = []
        dependencies: dict[str, Any] = {}
        if run["input_snapshot"]["base_knowledge_version_id"] != base_id:
            raise AccountError("STATE_REVISION_CONFLICT", 409)
        if rebuild:
            materials, dependencies = retained_materials(
                conn, store, files, project, actor, state, run
            )
        elif base_id is not None and verify_baseline:
            checked = read_baseline_vectors(
                conn,
                project_id,
                UUID(base_id),
                run["ingestion_confirmation"]["retained_papers"],
                retained_materials=tuple(
                    run["ingestion_confirmation"].get("retained_materials", [])
                ),
            )
            if baseline is not None and baseline != checked:
                raise AccountError("STATE_REVISION_CONFLICT", 409)
            baseline = checked
        if baseline is not None:
            for sid, revision in baseline.source_revisions.items():
                source = classification(state, project, sid)
                if source["source"]["content_revision"] != revision or not allowed(
                    state, actor, project, sid
                ):
                    raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
                dependencies[sid] = {
                    "source": source["source"],
                    "classification_revision": source["revision"],
                    "policy_revision": policy_view(state, actor, project)["revision"],
                }
            if content_digest(dependencies) != baseline.dependency_digest:
                raise AccountError("STATE_REVISION_CONFLICT", 409)
            if verify_baseline:
                baseline.verify_artifacts(conn, files, project_id)
        for candidate_id, identity in zip(selected, identities, strict=True):
            asset, revision, candidate = identity
            is_material = candidate.get("kind") == "material"
            obj = (
                conn.execute(
                    sa.select(paper_objects).where(
                        paper_objects.c.project_id == project_id,
                        (
                            paper_objects.c.material_revision_id
                            if is_material
                            else paper_objects.c.paper_revision_id
                        )
                        == UUID(revision),
                        paper_objects.c.kind == "text",
                        paper_objects.c.attempt_id == attempt_id,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if obj is None:
                raise AccountError("STORAGE_FILE_UNAVAILABLE", 410)
            require_build_protection(
                conn,
                project_id,
                obj["id"],
                run_id,
                attempt_id,
                run["slot_epoch"],
                run["lease_until"],
            )
            try:
                raw = files.read(project_id, attempt_id, obj["id"], obj["sha256"])
                text = raw.decode("utf-8")
            except OSError, ValueError, UnicodeError:
                raise AccountError("STORAGE_FILE_UNAVAILABLE", 410) from None
            if (
                len(raw) != obj["size_bytes"]
                or hashlib.sha256(raw).hexdigest() != candidate["processing"]["text_digest"]
                or not text.strip()
            ):
                raise AccountError("STORAGE_FILE_UNAVAILABLE", 410)
            lineage = obj["dependencies"]
            for sid in lineage["source_ids"]:
                source = classification(state, project, sid)
                dependencies[sid] = {
                    "source": source["source"],
                    "classification_revision": source["revision"],
                    "policy_revision": policy_view(state, actor, project)["revision"],
                }
            materials.append(
                {
                    "candidate": copy.deepcopy(candidate),
                    "identity": {"asset_id": asset, "asset_revision": revision},
                    "object": dict(obj),
                    "text": text,
                }
            )
        if datetime.fromisoformat(run["lease_until"]) <= datetime.now(UTC):
            raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
        return run, materials, content_digest(dependencies)

    with store.account.engine.begin() as conn:
        frozen_run, materials, dependency_digest = current(conn, verify_baseline=True)
        material_digest = content_digest(
            [
                {
                    "candidate_id": item["candidate"]["id"],
                    "candidate_revision": item["candidate"]["revision"],
                    "paper_revision_id": item["identity"]["asset_revision"],
                    "text_object_id": str(item["object"]["id"]),
                    "text_digest": item["object"]["sha256"],
                    "locators": item["object"]["locators"],
                    "dependencies": item["object"]["dependencies"],
                }
                for item in materials
            ]
        )
        previous = frozen_run.get("vector_build")
        if previous:
            saved_profile = previous["profile"]
            expected_build_profile = vector_build_profile(
                frozen_run,
                saved_profile["embedding"],
                table_verifier=table_source.revision
                if table_source is not None
                else saved_profile.get("table_verifier_revision"),
            )
            view_id = UUID(previous["view_id"])
            view = (
                conn.execute(
                    sa.select(vector_views).where(
                        vector_views.c.project_id == project_id, vector_views.c.id == view_id
                    )
                )
                .mappings()
                .one_or_none()
            )
            expected = {UUID(identity) for identity in previous["chunks"]}
            if (
                view is None
                or view["run_id"] != run_id
                or view["attempt_id"] != attempt_id
                or view["slot_epoch"] != frozen_run["slot_epoch"]
                or view["input_revision"] != UUID(frozen_run["effective_input_revision"])
                or view["candidate_revision"] != UUID(frozen_run["candidate_revision"])
                or not valid_profile(saved_profile["embedding"])
                or (
                    baseline is not None
                    and (
                        saved_profile != baseline.profile or not baseline.members.keys() <= expected
                    )
                )
                or saved_profile != expected_build_profile
                or view["build_profile_id"] != content_digest(previous["profile"])
                or previous["profile_id"] != view["build_profile_id"]
                or view["profile_id"] != saved_profile["embedding"]["profile_id"]
                or view["dependency_digest"] != dependency_digest
                or previous["dependency_digest"] != dependency_digest
                or previous.get("material_digest") != material_digest
                or conn.scalar(
                    sa.select(profiles.c.body).where(profiles.c.id == view["profile_id"])
                )
                != previous["profile"]["embedding"]
                or verify_vector_view(conn, project_id, view_id, expected) != previous["digest"]
            ):
                raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
            return copy.deepcopy(previous)
        if frozen_run.get("vector_build_claim"):
            raise AccountError("LOCK_CONTENT_BUSY", 409)
        claim_id = str(uuid4())
        expected_claim: dict[str, Any] = {
            "id": claim_id,
            "attempt_id": str(attempt_id),
            "state": "running",
            "material_digest": material_digest,
            "dependency_digest": dependency_digest,
        }
        from rpb.adapters.runs import persist

        frozen_run["vector_build_claim"] = expected_claim
        persist(conn, frozen_run)

    @contextmanager
    def permit() -> Any:
        if table_source is not None and table_source.revision != source_revision:
            raise AccountError("STATE_REVISION_CONFLICT", 409)
        with store.account.engine.begin() as conn:
            live_run, live_materials, live_digest = current(conn)
            if (
                live_digest != dependency_digest
                or live_materials != materials
                or live_run["attempt_id"] != str(attempt_id)
                or live_run.get("vector_build_claim") != expected_claim
            ):
                raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
            yield

    try:
        manifests, other_materials = {}, materials
        if rebuild or any(
            item["content_format"] in WORD_MATERIAL_TYPES
            for item in frozen_run.get("frozen_supplements", [])
        ):
            # Native Word review data already describes the source. Only the
            # remaining inputs use the PDF layout diagnostics below.
            with permit():
                with store.account.engine.connect() as conn:
                    manifests, other_materials = resolve_word_tables(
                        conn, files, project_id, materials
                    )
        verified_revision = (
            table_source.revision
            if table_source is not None
            else baseline.profile.get("table_verifier_revision")
            if baseline is not None
            else None
        )
        try:
            if table_source is not None:
                manifests.update(
                    resolve_build_tables(
                        store,
                        files,
                        project_id,
                        run_id,
                        attempt_id,
                        frozen_run,
                        other_materials,
                        permit,
                        table_source,
                    )
                )
            else:
                detected_caption = None
                try:
                    require_no_unverified_tables(other_materials)
                except TableReviewRequired as detected:
                    detected_caption = detected
                try:
                    verified = resolve_build_tables(
                        store,
                        files,
                        project_id,
                        run_id,
                        attempt_id,
                        frozen_run,
                        other_materials,
                        permit,
                        None,
                    )
                except AccountError:
                    if detected_caption is not None:
                        raise detected_caption from None
                    raise
                manifests.update(verified)
                if verified:
                    verified_revision = next(iter(verified.values())).verifier_revision
        except TableReviewRequired as review:
            enrich_pending_review(
                store,
                files,
                project_id,
                run_id,
                attempt_id,
                frozen_run,
                other_materials,
                review,
                permit,
            )
            raise
        with port_factory(permit) as port:
            profile = copy.deepcopy(port.profile)
            if not valid_profile(profile):
                raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
            build_profile = vector_build_profile(
                frozen_run,
                profile,
                table_verifier=verified_revision,
            )
            if baseline is not None and build_profile != baseline.profile:
                raise AccountError("STATE_REVISION_CONFLICT", 409)
            profile_id = content_digest(build_profile)
            with store.account.engine.begin() as conn:
                live, actual, digest = current(conn)
                if (
                    live.get("vector_build_claim") != expected_claim
                    or actual != materials
                    or digest != dependency_digest
                ):
                    raise AccountError("STATE_REVISION_CONFLICT", 409)
                frozen_claim = dict(
                    expected_claim,
                    build_profile_id=profile_id,
                    build_profile=build_profile,
                    table_manifests={
                        key: freeze_manifest(
                            next(m["text"] for m in materials if str(m["object"]["id"]) == key),
                            value,
                        )[1]
                        for key, value in manifests.items()
                    },
                )
                live["vector_build_claim"] = frozen_claim
                persist(conn, live)
            expected_claim = frozen_claim
            prepared = []
            prepared_roots = []
            for material in materials:
                manifest = manifests.get(str(material["object"]["id"]))
                roots = {}
                if manifest is not None:
                    plan = plan_table_build(material["text"], port, manifest)
                    pieces = plan.vector_parts
                    for part in plan.graph_parts:
                        if isinstance(part, TableEvidenceRange):
                            roots[part.structure_id] = str(
                                uuid5(
                                    NAMESPACE_URL,
                                    f"rpb/table-source/{project_id}/{plan.manifest_digest}/{part.table_id}/{part.structure_id}",
                                )
                            )
                    for part in plan.graph_parts:
                        if isinstance(part, TableEvidenceRange):
                            table = next(t for t in manifest.tables if t.id == part.table_id)
                            binding = dict(
                                role="graph_source",
                                manifest_digest=plan.manifest_digest,
                                table_id=part.table_id,
                                structure_id=part.structure_id,
                                graph_source_ids=[
                                    roots[table.id],
                                    *[roots[n.id] for n in table.notes],
                                ],
                            )
                            prepared_roots.append(
                                (material, part, binding, UUID(roots[part.structure_id]))
                            )
                else:
                    pieces = split_text(material["text"], port)
                for piece in pieces:
                    text = material["text"][piece.start : piece.end]
                    vector = port.embed(text)
                    locators = [
                        {
                            "start_offset": max(piece.start, part["start_offset"]),
                            "end_offset": min(piece.end, part["end_offset"]),
                            "page": part["page"],
                        }
                        for part in material["object"]["locators"]
                        if part["start_offset"] < piece.end and part["end_offset"] > piece.start
                    ]
                    binding = (
                        dict(role="prose", manifest_digest=plan.manifest_digest)
                        if manifest is not None
                        else None
                    )
                    if isinstance(piece, TableFragment):
                        table = next(t for t in manifest.tables if t.id == piece.table_id)
                        binding = dict(
                            role="vector_child",
                            manifest_digest=plan.manifest_digest,
                            table_id=piece.table_id,
                            structure_id=piece.structure_id,
                            header_ids=list(piece.header_ids),
                            shared_cell_ids=list(piece.shared_cell_ids),
                            note_ids=list(piece.note_ids),
                            graph_source_ids=[roots[table.id], *[roots[n.id] for n in table.notes]],
                        )
                    prepared.append((material, piece, text, vector, locators, binding))
            if not prepared:
                raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
        with store.account.engine.begin() as conn:
            if table_source is not None and table_source.revision != source_revision:
                raise AccountError("STATE_REVISION_CONFLICT", 409)
            run, live_materials, live_digest = current(conn, verify_baseline=True)
            if live_materials != materials or live_digest != dependency_digest:
                raise AccountError("STATE_REVISION_CONFLICT", 409)
            if run.get("vector_build") or run.get("vector_build_claim") != expected_claim:
                raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
            conn.execute(
                insert(profiles)
                .values(id=profile["profile_id"], body=profile)
                .on_conflict_do_nothing()
            )
            if (
                conn.scalar(
                    sa.select(profiles.c.body).where(profiles.c.id == profile["profile_id"])
                )
                != profile
            ):
                raise AccountError("STATE_REVISION_CONFLICT", 409)
            view_id = uuid4()
            conn.execute(
                vector_views.insert().values(
                    id=view_id,
                    project_id=project_id,
                    run_id=run_id,
                    attempt_id=attempt_id,
                    slot_epoch=run["slot_epoch"],
                    input_revision=UUID(run["effective_input_revision"]),
                    candidate_revision=UUID(run["candidate_revision"]),
                    build_profile_id=profile_id,
                    dependency_digest=dependency_digest,
                    profile_id=profile["profile_id"],
                )
            )
            expected_chunks = set(baseline.members) if baseline is not None else set()
            if baseline is not None and baseline.members:
                conn.execute(
                    vector_members.insert(),
                    [
                        dict(
                            project_id=project_id,
                            view_id=view_id,
                            embedding_id=embedding,
                            profile_id=profile["profile_id"],
                        )
                        for embedding in baseline.members.values()
                    ],
                )
            for material in materials:
                manifest = manifests.get(str(material["object"]["id"]))
                if manifest is not None:
                    store_table_manifest(
                        conn,
                        project_id,
                        run_id,
                        material["object"]["id"],
                        material["text"],
                        manifest,
                    )
            for material, piece, binding, root_id in prepared_roots:
                root_data = dict(
                    project_id=project_id,
                    asset_id=UUID(material["identity"]["asset_id"]),
                    asset_revision=UUID(material["identity"]["asset_revision"]),
                    text_revision_id=material["object"]["id"],
                    start_offset=piece.start,
                    end_offset=piece.end,
                    text_digest=hashlib.sha256(piece.text.encode()).hexdigest(),
                    source_kind=material["candidate"]["processing"]["text_source_kind"],
                    chunker_revision="logical-table-source-v1:" + binding["manifest_digest"],
                    table_structure=binding,
                    locators=[
                        dict(
                            start_offset=max(piece.start, p["start_offset"]),
                            end_offset=min(piece.end, p["end_offset"]),
                            page=p["page"],
                        )
                        for p in material["object"]["locators"]
                        if p["start_offset"] < piece.end and p["end_offset"] > piece.start
                    ],
                    dependencies=material["object"]["dependencies"],
                )
                conn.execute(
                    insert(chunks)
                    .values(id=root_id, run_id=run_id, **root_data)
                    .on_conflict_do_nothing()
                )
                if (
                    conn.scalar(sa.select(chunks.c.id).filter_by(id=root_id, **root_data))
                    != root_id
                ):
                    raise AccountError("STATE_REVISION_CONFLICT", 409)
            for material, piece, text, vector, locators, binding in prepared:
                chunk_data = dict(
                    project_id=project_id,
                    asset_id=UUID(material["identity"]["asset_id"]),
                    asset_revision=UUID(material["identity"]["asset_revision"]),
                    text_revision_id=material["object"]["id"],
                    start_offset=piece.start,
                    end_offset=piece.end,
                    text_digest=hashlib.sha256(text.encode()).hexdigest(),
                    source_kind=material["candidate"]["processing"]["text_source_kind"],
                    chunker_revision=(
                        "paragraph-token-table-v3:" + binding["manifest_digest"]
                        if binding
                        else "paragraph-token-table-gate-v2"
                    ),
                    locators=locators,
                    dependencies=material["object"]["dependencies"],
                    table_structure=binding,
                )
                # Recomputed output may have the exact same immutable semantic key.
                # Share its physical row only after equality of every content field.
                chunk_id = conn.scalar(
                    insert(chunks)
                    .values(id=uuid4(), run_id=run_id, **chunk_data)
                    .on_conflict_do_nothing(constraint="uq_chunk_identity")
                    .returning(chunks.c.id)
                )
                if chunk_id is None:
                    chunk_id = conn.scalar(sa.select(chunks.c.id).filter_by(**chunk_data))
                if chunk_id is None or chunk_id in expected_chunks:
                    raise AccountError("STATE_REVISION_CONFLICT", 409)
                expected_chunks.add(chunk_id)
                embedding_data = dict(
                    project_id=project_id,
                    chunk_id=chunk_id,
                    profile_id=profile["profile_id"],
                    embedding=vector,
                )
                embedding_id = conn.scalar(
                    insert(embeddings)
                    .values(id=uuid4(), **embedding_data)
                    .on_conflict_do_nothing(constraint="uq_embedding_identity")
                    .returning(embeddings.c.id)
                )
                if embedding_id is None:
                    embedding_id = conn.scalar(
                        sa.select(embeddings.c.id).filter_by(**embedding_data)
                    )
                if embedding_id is None:
                    raise AccountError("STATE_REVISION_CONFLICT", 409)
                conn.execute(
                    vector_members.insert().values(
                        project_id=project_id,
                        view_id=view_id,
                        embedding_id=embedding_id,
                        profile_id=profile["profile_id"],
                    )
                )
            digest = seal_vector_view(conn, project_id, view_id, expected_chunks)
            run["vector_build"] = {
                "view_id": str(view_id),
                "digest": digest,
                "profile": build_profile,
                "profile_id": profile_id,
                "dependency_digest": dependency_digest,
                "material_digest": material_digest,
                "chunks": [str(x) for x in sorted(expected_chunks)],
                "table_manifests": expected_claim.get("table_manifests", {}),
            }
            if datetime.fromisoformat(run["lease_until"]) <= datetime.now(UTC):
                raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
            run["vector_build_claim"]["state"] = "succeeded"
            from rpb.adapters.runs import persist

            persist(conn, run)
            return copy.deepcopy(run["vector_build"])
    except BaseException as failure:
        try:
            record_failure(
                store,
                actor,
                project_id,
                run_id,
                attempt_id,
                "vector_build_claim",
                claim_id,
                failure,
                expected_claim=expected_claim,
                publication_claim_id=publication_claim_id,
            )
        except BuildClaimChanged:
            raise
        except Exception:
            # A revoked write fence may prevent any diagnostic update.
            pass
        raise
