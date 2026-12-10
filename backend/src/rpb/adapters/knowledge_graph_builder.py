"""Build an isolated, evidence-bearing graph from a sealed vector view."""

import copy
import hashlib
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from threading import Event, RLock
from typing import Any
from uuid import UUID, uuid4

import sqlalchemy as sa

from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.knowledge_baseline_papers import content_digest
from rpb.adapters.knowledge_build_failure import (
    BuildClaimChanged,
    record_failure,
    require_publication_claim,
)
from rpb.adapters.knowledge_build_tables import (
    chunks,
    graph_edges,
    graph_extractions,
    graph_labels,
    graph_nodes,
    graph_supports,
    graph_views,
)
from rpb.adapters.knowledge_chunk_integrity import verify_chunk_closure
from rpb.adapters.knowledge_graph_baseline import (
    BaselineGraph,
    copy_graph_members,
    metadata_dependency,
    read_baseline_graph,
)
from rpb.adapters.knowledge_graph_mentions import storage_revision
from rpb.adapters.knowledge_graph_seal import seal_graph_view, verify_graph_view
from rpb.adapters.knowledge_material_stage import build_candidate
from rpb.adapters.knowledge_object_stage import require_build_protection
from rpb.adapters.knowledge_paper_stage import locked_build_run
from rpb.adapters.knowledge_paper_tables import objects as paper_objects
from rpb.adapters.knowledge_rebuild import rebuild_requested, retained_materials
from rpb.adapters.knowledge_table_links import graph_source_ids, source_context
from rpb.adapters.knowledge_vector_builder import build_vector_view
from rpb.adapters.knowledge_vector_seal import verify_vector_view
from rpb.adapters.run_tables import runs
from rpb.adapters.search_term_worker import TermWorker
from rpb.adapters.search_terms import classification, load, policy_view
from rpb.modules.account_config.application.ports import AccountError
from rpb.modules.knowledge.domain.graph_validation import validate_extraction
from rpb.modules.knowledge.domain.scientific_assertion import REVISION, project_assertion
from rpb.modules.knowledge.domain.table_build_plan import plan_table_build


def build_graph_view(
    store: Any,
    file_root: Path,
    actor: UUID,
    project_id: UUID,
    run_id: UUID,
    attempt_id: UUID,
    provider: Any,
    *,
    publish: bool = False,
    tokenizer_factory: Any = None,
    publication_claim_id: str | None = None,
) -> dict[str, Any]:
    """Run validated extraction per chunk; graph and vector remain unpublished."""

    def no_model(_permit: Any) -> Any:
        raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)

    vector = build_vector_view(
        store,
        file_root,
        actor,
        project_id,
        run_id,
        attempt_id,
        no_model,
        publication_claim_id=publication_claim_id,
    )
    files, guard = ImmutableFileStore(file_root), TermWorker(store.terms, None)
    vector_chunk_ids = {UUID(x) for x in vector["chunks"]}
    with store.account.engine.connect() as conn:
        chunk_ids = graph_source_ids(conn, project_id, vector_chunk_ids)

    def current(
        conn: Any, verified: BaselineGraph | None = None
    ) -> tuple[Any, list[Any], str, str, BaselineGraph | None]:
        initial = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == run_id))
        if initial and publication_claim_id is not None:
            require_publication_claim(initial, publication_claim_id)
        if not initial or initial.get("vector_build") != vector:
            raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
        preview = initial["ingestion_confirmation"]["preview"]
        selected = preview["valid_papers"] + preview.get("valid_materials", [])
        rebuild = rebuild_requested(initial)
        if rebuild and not selected:
            locked_build_run(conn, store, actor, project_id, run_id, attempt_id)
        identities = {
            candidate: build_candidate(
                conn, store, actor, project_id, run_id, attempt_id, initial, candidate
            )
            for candidate in selected
        }
        run = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == run_id))
        if run.get("vector_build") != vector:
            raise AccountError("STATE_REVISION_CONFLICT", 409)
        project = store.terms.project(conn, actor, project_id, write=True)
        state = load(conn, project)
        candidates = {cid: value[2] for cid, value in identities.items()}
        pinned_texts = set()
        material, dependencies, metadata_dependencies, secret = [], {}, {}, None
        baseline = None
        new_chunks = chunk_ids
        if rebuild:
            retained, _ = retained_materials(conn, store, files, project, actor, state, run)
            for item in retained:
                cid = item["candidate"]["id"]
                candidates[cid] = item["candidate"]
                identities[cid] = (
                    item["identity"]["project_paper_id"],
                    item["identity"]["paper_revision_id"],
                    item["candidate"],
                )
                pinned_texts.add(item["object"]["id"])
        elif run["input_snapshot"]["base_knowledge_version_id"] is not None:
            baseline = read_baseline_graph(
                conn, files, project, actor, state, run, vector["profile_id"], verified
            )
            if not baseline.fragments.keys() <= chunk_ids:
                raise AccountError("STATE_REVISION_CONFLICT", 409)
            new_chunks = chunk_ids - baseline.fragments.keys()
            dependencies.update(baseline.text_dependencies)
            metadata_dependencies.update(baseline.metadata_dependencies)
        if verified is None:
            verify_vector_view(conn, project_id, UUID(vector["view_id"]), vector_chunk_ids)
        closures: dict[UUID, dict[str, Any]] = {}
        # One protected transaction only; every later permit rereads source records.
        structure_cache = {}
        rows = list(
            conn.execute(
                sa.select(chunks)
                .where(chunks.c.project_id == project_id, chunks.c.id.in_(new_chunks))
                .order_by(chunks.c.id)
            ).mappings()
        )
        by_asset = {item[0]: cid for cid, item in identities.items()}
        if len(rows) != len(new_chunks) or {str(row["asset_id"]) for row in rows} != set(by_asset):
            raise AccountError("STORAGE_FILE_UNAVAILABLE", 410)
        for row in rows:
            candidate_id = by_asset.get(str(row["asset_id"]))
            if candidate_id is None or str(row["asset_revision"]) != identities[candidate_id][1]:
                raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
            candidate = candidates[candidate_id]
            metadata_source = candidate.get("metadata_source_id", candidate_id)
            meta_deps = metadata_dependency(state, actor, project, metadata_source)
            metadata_dependencies[metadata_source] = meta_deps
            obj = (
                conn.execute(
                    sa.select(paper_objects).where(
                        paper_objects.c.project_id == project_id,
                        paper_objects.c.id == row["text_revision_id"],
                        (
                            paper_objects.c.material_revision_id
                            if candidate.get("kind") == "material"
                            else paper_objects.c.paper_revision_id
                        )
                        == row["asset_revision"],
                        paper_objects.c.kind == "text",
                    )
                )
                .mappings()
                .one_or_none()
            )
            if obj is None or obj["dependencies"] != row["dependencies"]:
                raise AccountError("STORAGE_FILE_UNAVAILABLE", 410)
            if obj["id"] not in pinned_texts:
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
                text = files.read(project_id, obj["attempt_id"], obj["id"], obj["sha256"]).decode(
                    "utf-8"
                )
            except OSError, ValueError, UnicodeError:
                raise AccountError("STORAGE_FILE_UNAVAILABLE", 410) from None
            closure = closures.setdefault(
                obj["id"],
                {
                    "text": text,
                    "object": dict(obj),
                    "source_kind": candidate["processing"]["text_source_kind"],
                    "chunks": [],
                    "table_manifests": {},
                },
            )
            if closure["text"] != text or closure["object"] != dict(obj):
                raise AccountError("STATE_REVISION_CONFLICT", 409)
            closure["chunks"].append(dict(row))
            manifest, table_context = source_context(
                conn,
                project_id,
                row,
                text,
                vector["profile"].get("table_verifier_revision", ""),
                cache=structure_cache,
            )
            if manifest is not None:
                closure["table_manifests"][row["table_structure"]["manifest_digest"]] = manifest
            fragment = text[row["start_offset"] : row["end_offset"]]
            if (
                not fragment
                or row["end_offset"] > len(text)
                or hashlib.sha256(fragment.encode()).hexdigest() != row["text_digest"]
            ):
                raise AccountError("STORAGE_FILE_UNAVAILABLE", 410)
            for sid in obj["dependencies"]["source_ids"]:
                source = classification(state, project, sid)
                dependencies[sid] = {
                    "source": source["source"],
                    "classification_revision": source["revision"],
                    "policy_revision": policy_view(state, actor, project)["revision"],
                }
                job = {
                    "owner_id": str(actor),
                    "authority_epoch": run["authority_epoch"],
                    "source_id": sid,
                    "model_selection": run["config_snapshot"]["model_selection"],
                    "config": run["model_config"],
                }
                _, credential = guard.check(conn, project, state, job)
                if secret is not None and secret != credential:
                    raise AccountError("CONFIG_SECRET_UNAVAILABLE", 409)
                secret = credential
            material.append(
                {
                    "chunk": dict(row),
                    "candidate": copy.deepcopy(candidate),
                    "text": fragment,
                    "metadata_dependencies": meta_deps,
                    "table_context": table_context,
                    "table_manifest": manifest,
                    "source_text": text if manifest is not None else None,
                }
            )
        for closure in closures.values():
            verify_chunk_closure(
                closure["text"],
                closure["object"],
                closure["source_kind"],
                closure["chunks"],
                table_manifest_digests=set(closure["table_manifests"]) or None,
            )
        dep_digest = content_digest(dependencies)
        if dep_digest != vector["dependency_digest"] or secret is None:
            raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
        if datetime.fromisoformat(run["lease_until"]) <= datetime.now(UTC):
            raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
        return (
            run,
            material,
            content_digest({"text": dependencies, "metadata": metadata_dependencies}),
            secret,
            baseline,
        )

    if publish:
        from rpb.modules.knowledge.domain.chunking import split_text

        with store.account.engine.begin() as conn:
            initial, frozen, frozen_digest, _, _ = current(conn)
            if not initial.get("graph_build") or not tokenizer_factory:
                raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)

        @contextmanager
        def tokenizer_permit() -> Any:
            with store.account.engine.begin() as conn:
                _, actual, digest, _, _ = current(conn)
                if actual != frozen or digest != frozen_digest:
                    raise AccountError("STATE_REVISION_CONFLICT", 409)
                yield

        grouped: dict[UUID, list[Any]] = {}
        for item in frozen:
            grouped.setdefault(item["chunk"]["text_revision_id"], []).append(item)
        with tokenizer_factory(tokenizer_permit) as tokenizer:
            if tokenizer.profile != vector["profile"]["embedding"]:
                raise AccountError("STATE_REVISION_CONFLICT", 409)
            for items in grouped.values():
                items.sort(key=lambda item: item["chunk"]["start_offset"])
                if items[0]["table_manifest"] is not None:
                    plan = plan_table_build(
                        items[0]["source_text"], tokenizer, items[0]["table_manifest"]
                    )
                    if [(x["chunk"]["start_offset"], x["chunk"]["end_offset"]) for x in items] != [
                        (x.start, x.end) for x in plan.graph_parts
                    ]:
                        raise AccountError("STORAGE_FILE_UNAVAILABLE", 410)
                    with store.account.engine.connect() as conn:
                        children = list(
                            conn.execute(
                                sa.select(chunks)
                                .where(
                                    chunks.c.project_id == project_id,
                                    chunks.c.id.in_(vector_chunk_ids),
                                    chunks.c.text_revision_id
                                    == items[0]["chunk"]["text_revision_id"],
                                )
                                .order_by(chunks.c.start_offset, chunks.c.end_offset)
                            ).mappings()
                        )
                        if [(x["start_offset"], x["end_offset"]) for x in children] != [
                            (x.start, x.end) for x in plan.vector_parts
                        ]:
                            raise AccountError("STORAGE_FILE_UNAVAILABLE", 410)
                        structure_cache = {}
                        for child, part in zip(children, plan.vector_parts, strict=True):
                            binding = child["table_structure"]
                            if hasattr(part, "table_id") and (
                                binding["table_id"] != part.table_id
                                or binding["structure_id"] != part.structure_id
                            ):
                                raise AccountError("STORAGE_FILE_UNAVAILABLE", 410)
                            source_context(
                                conn,
                                project_id,
                                child,
                                items[0]["source_text"],
                                vector["profile"].get("table_verifier_revision", ""),
                                cache=structure_cache,
                            )
                    continue
                covered = 0
                parts = []
                ranges = []
                for item in items:
                    start, end = item["chunk"]["start_offset"], item["chunk"]["end_offset"]
                    if start > covered or end <= covered:
                        raise AccountError("STORAGE_FILE_UNAVAILABLE", 410)
                    parts.append(item["text"][covered - start :])
                    ranges.append((start, end))
                    covered = end
                if ranges != [
                    (part.start, part.end) for part in split_text("".join(parts), tokenizer)
                ]:
                    raise AccountError("STORAGE_FILE_UNAVAILABLE", 410)
    with store.account.engine.begin() as conn:
        run, material, dependency_digest, secret, baseline = current(conn)
        if publish and (material != frozen or dependency_digest != frozen_digest):
            raise AccountError("STATE_REVISION_CONFLICT", 409)
        previous = run.get("graph_build")
        if previous:
            view = (
                conn.execute(
                    sa.select(graph_views).where(
                        graph_views.c.project_id == project_id,
                        graph_views.c.id == UUID(previous["view_id"]),
                    )
                )
                .mappings()
                .one_or_none()
            )
            if (
                view is None
                or view["run_id"] != run_id
                or view["attempt_id"] != attempt_id
                or view["slot_epoch"] != run["slot_epoch"]
                or view["input_revision"] != UUID(run["effective_input_revision"])
                or view["candidate_revision"] != UUID(run["candidate_revision"])
                or view["build_profile_id"] != vector["profile_id"]
                or view["dependency_digest"] != dependency_digest
                or previous["vector_view_id"] != vector["view_id"]
                or previous["profile_id"] != vector["profile_id"]
                or previous["dependency_digest"] != dependency_digest
                or verify_graph_view(
                    conn,
                    project_id,
                    UUID(previous["view_id"]),
                    chunk_ids,
                    (baseline.fragments if baseline else {})
                    | {item["chunk"]["id"]: item["text"] for item in material},
                    build_profile=vector["profile"],
                )
                != previous["digest"]
            ):
                raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
            if publish:
                from rpb.adapters.first_publication import prepare_verified

                project = store.terms.project(conn, actor, project_id, write=True)
                return prepare_verified(
                    conn,
                    file_root,
                    run,
                    material,
                    vector,
                    previous,
                    project,
                    load(conn, project),
                    publication_claim_id,
                )
            return copy.deepcopy(previous)
        if publish:
            raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
        if run.get("graph_build_claim"):
            raise AccountError("LOCK_CONTENT_BUSY", 409)
        claim_id = str(uuid4())
        expected_claim = {
            "id": claim_id,
            "attempt_id": str(attempt_id),
            "state": "running",
        }
        from rpb.adapters.runs import persist

        run["graph_build_claim"] = expected_claim
        persist(conn, run)

    dispatch_lock = RLock()
    stopped = Event()
    failures: list[BaseException] = []

    @contextmanager
    def permit() -> Any:
        with dispatch_lock:
            if stopped.is_set():
                raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
            with store.account.engine.begin() as conn:
                live, actual, digest, credential, _ = current(conn, baseline)
                if (
                    actual != material
                    or digest != dependency_digest
                    or credential != secret
                    or live.get("graph_build_claim") != expected_claim
                ):
                    raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
                yield

    def record_correction(item: dict, audit: dict) -> None:
        with dispatch_lock:
            if stopped.is_set():
                raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
            # Persist each boundary before dispatch; use the same live execution fence as HTTP.
            updated = copy.deepcopy(expected_claim)
            updated.setdefault("correction_audits", {})[str(item["chunk"]["id"])] = {
                "text_digest": item["chunk"]["text_digest"],
                "audit": copy.deepcopy(audit),
            }
            with store.account.engine.begin() as conn:
                live, actual, digest, credential, _ = current(conn, baseline)
                if (
                    actual != material
                    or digest != dependency_digest
                    or credential != secret
                    or live.get("graph_build_claim") != expected_claim
                ):
                    raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
                live["graph_build_claim"] = updated
                persist(conn, live)
            expected_claim.clear()
            expected_claim.update(updated)

    graph_config = run["model_config"]
    if "graph_timeout_seconds" in run["config_snapshot"]:
        graph_config = {
            **graph_config,
            "timeout_seconds": run["config_snapshot"]["graph_timeout_seconds"],
        }

    def extract_item(item: dict) -> tuple:
        try:
            metadata = {**item["table_context"], "graph_schema_revision": "entity-mentions-v2"}
            if hasattr(provider, "extract_with_report") and vector["profile"].get(
                "scientific_assertion_revision"
            ):
                metadata["scientific_assertion_revision"] = vector["profile"][
                    "scientific_assertion_revision"
                ]
            strategy = vector["profile"].get("graph_extraction_strategy")
            if strategy in ("evidence-first-v1", "evidence-first-v2"):
                metadata["graph_extraction_strategy"] = strategy
            args = (
                graph_config,
                run["config_snapshot"]["model_selection"]["model_id"],
                secret,
                item["text"],
                metadata,
                permit,
            )
            report = None
            if hasattr(provider, "extract_with_report"):
                try:
                    options = {}
                    if getattr(provider, "correction_policy", None) is not None:
                        options["record_attempt"] = lambda audit: record_correction(item, audit)
                    extraction = provider.extract_with_report(*args, **options)
                except Exception as failure:
                    if hasattr(failure, "graph_validation_report"):
                        failure.graph_validation_chunk_id = str(item["chunk"]["id"])
                    raise
                entities, claims, report = extraction.entities, extraction.claims, extraction.report
            else:
                entities, claims = provider.extract(*args)
            proposal = {
                "entities": [asdict(entity) for entity in entities],
                "claims": [
                    {**asdict(claim), "quote": item["text"][claim.start : claim.end]}
                    for claim in claims
                ],
            }
            if report and report.get("validation_revision", report.get("revision")) in {
                "entity-mentions-v1",
                "entity-mentions-structures-v1",
                "entity-mentions-v2",
                "entity-mentions-structures-v2",
            }:
                from rpb.modules.knowledge.domain.graph_correction import replay_report

                checked_mentions = replay_report(
                    item["text"], report, item["table_context"].get("structure_scopes")
                )
                proposal["mentions"] = [asdict(m) for m in checked_mentions.mentions]
                return (
                    item,
                    checked_mentions.entities,
                    checked_mentions.claims,
                    content_digest(proposal),
                    report,
                )
            checked = validate_extraction(item["text"], proposal)
            return (item, checked[0], checked[1], content_digest(proposal), report)

        except BaseException as failure:
            with dispatch_lock:
                if not failures:
                    failures.append(failure)
                stopped.set()
            raise

    try:
        proposals = []
        # Bounded batches avoid queued work after failure; drain in-flight calls before diagnosis.
        with ThreadPoolExecutor(max_workers=5, thread_name_prefix="graph-extract") as pool:
            for offset in range(0, len(material), 5):
                batch = [pool.submit(extract_item, item) for item in material[offset : offset + 5]]
                try:
                    proposals.extend(future.result() for future in batch)
                except BaseException as failure:
                    with dispatch_lock:
                        if not failures:
                            failures.append(failure)
                        stopped.set()
                    raise failures[0]

        with store.account.engine.begin() as conn:
            live, actual, digest, _, live_base = current(conn)
            if (
                actual != material
                or live_base != baseline
                or digest != dependency_digest
                or live.get("graph_build_claim") != expected_claim
            ):
                raise AccountError("STATE_REVISION_CONFLICT", 409)
            view_id = uuid4()
            conn.execute(
                graph_views.insert().values(
                    id=view_id,
                    project_id=project_id,
                    run_id=run_id,
                    attempt_id=attempt_id,
                    slot_epoch=live["slot_epoch"],
                    input_revision=UUID(live["effective_input_revision"]),
                    candidate_revision=UUID(live["candidate_revision"]),
                    build_profile_id=vector["profile_id"],
                    dependency_digest=dependency_digest,
                )
            )
            node_ids = (
                copy_graph_members(conn, project_id, live_base.view, view_id) if live_base else {}
            )

            def node(kind: str, identity: str) -> UUID:
                key = (kind, identity)
                if key not in node_ids:
                    node_ids[key] = uuid4()
                    conn.execute(
                        graph_nodes.insert().values(
                            project_id=project_id,
                            view_id=view_id,
                            id=node_ids[key],
                            kind=kind,
                            identity_key=identity,
                        )
                    )
                return node_ids[key]

            def label(node_id: UUID, value: str, source: dict[str, Any], deps: Any) -> UUID:
                label_id = uuid4()
                conn.execute(
                    graph_labels.insert().values(
                        project_id=project_id,
                        view_id=view_id,
                        id=label_id,
                        node_id=node_id,
                        label=value,
                        source=source,
                        dependencies=deps,
                    )
                )

                return label_id

            def edge(
                source: UUID,
                target: UUID,
                predicate: str,
                support: dict[str, Any],
                deps: Any,
                endpoint_mentions: dict | None = None,
                scientific_assertion: dict | None = None,
            ) -> None:
                identity = uuid4()
                conn.execute(
                    graph_edges.insert().values(
                        project_id=project_id,
                        view_id=view_id,
                        id=identity,
                        source_id=source,
                        target_id=target,
                        predicate=predicate,
                        extractor_revision=storage_revision(report)
                        if endpoint_mentions is not None
                        else "single-slice-partial-v1",
                        endpoint_mentions=endpoint_mentions,
                        scientific_assertion=scientific_assertion,
                        confidence=None,
                        dependencies=deps,
                    )
                )
                conn.execute(
                    graph_supports.insert().values(
                        project_id=project_id,
                        view_id=view_id,
                        id=uuid4(),
                        edge_id=identity,
                        dependencies=deps,
                        **support,
                    )
                )

            for item, entities, claims, proposal_digest, report in proposals:
                chunk, candidate, text = item["chunk"], item["candidate"], item["text"]
                deps = chunk["dependencies"]
                aid, arev, tid, cid = (
                    chunk["asset_id"],
                    chunk["asset_revision"],
                    chunk["text_revision_id"],
                    chunk["id"],
                )
                paper = node(
                    "material" if candidate.get("kind") == "material" else "paper", f"{aid}:{arev}"
                )
                chunk_node = node("chunk", str(cid))
                meta = {
                    "kind": "metadata",
                    "asset_id": aid,
                    "asset_revision": arev,
                    "metadata_revision": arev,
                    "field": "title",
                }
                label(
                    paper,
                    candidate["metadata"]["title"],
                    {k: str(v) if isinstance(v, UUID) else v for k, v in meta.items()},
                    item["metadata_dependencies"],
                )
                whole = {
                    "kind": "text",
                    "chunk_id": cid,
                    "text_revision_id": tid,
                    "start_offset": chunk["start_offset"],
                    "end_offset": chunk["end_offset"],
                }
                label(
                    chunk_node,
                    text,
                    {k: str(v) if isinstance(v, UUID) else v for k, v in whole.items()},
                    deps,
                )
                edge(chunk_node, paper, "belongs_to", whole, deps)
                for index, author in enumerate(candidate["metadata"].get("authors", [])):
                    author_node = node("author", f"{arev}:{index}")
                    author_support = {**meta, "field": "authors"}
                    label(
                        author_node,
                        author,
                        {
                            k: str(v) if isinstance(v, UUID) else v
                            for k, v in author_support.items()
                        },
                        item["metadata_dependencies"],
                    )
                    edge(
                        paper,
                        author_node,
                        "authored_by",
                        author_support,
                        item["metadata_dependencies"],
                    )
                mention_format = report and report.get(
                    "validation_revision", report.get("revision")
                ) in {
                    "entity-mentions-v1",
                    "entity-mentions-structures-v1",
                    "entity-mentions-v2",
                    "entity-mentions-structures-v2",
                }
                if mention_format:
                    entity_nodes = {
                        e.id: node(
                            e.kind,
                            "mention-entity:" + content_digest([str(cid), proposal_digest, e.id]),
                        )
                        for e in entities
                    }
                    by_entity = {e.id: e for e in entities}
                    mention_labels = {}
                    spans = {}
                    for m in report["resolved_mentions"]:
                        spans[m["id"]] = m["start"], m["end"]
                        support = {
                            "kind": "text",
                            "chunk_id": str(cid),
                            "text_revision_id": str(tid),
                            "start_offset": chunk["start_offset"] + m["start"],
                            "end_offset": chunk["start_offset"] + m["end"],
                        }
                        support["mention_local_id"] = m["id"]
                        mention_labels[m["id"]] = label(
                            entity_nodes[m["entity_id"]],
                            by_entity[m["entity_id"]].label,
                            support,
                            deps,
                        )
                    for claim in claims:
                        source = (
                            paper
                            if claim.source == "asset"
                            else chunk_node
                            if claim.source == "chunk"
                            else entity_nodes[claim.source]
                        )
                        support = {
                            "kind": "text",
                            "chunk_id": cid,
                            "text_revision_id": tid,
                            "start_offset": chunk["start_offset"] + claim.start,
                            "end_offset": chunk["start_offset"] + claim.end,
                        }
                        binding = {
                            "source": str(mention_labels[claim.source_mention])
                            if claim.source_mention
                            else None,
                            "target": str(mention_labels[claim.target_mention]),
                        }
                        edge(
                            source,
                            entity_nodes[claim.target],
                            claim.predicate,
                            support,
                            deps,
                            binding,
                            project_assertion(
                                text,
                                claim.start,
                                claim.end,
                                spans[claim.source_mention],
                                spans[claim.target_mention],
                            )
                            if claim.predicate == "related_to"
                            and vector["profile"].get("scientific_assertion_revision") == REVISION
                            else None,
                        )
                else:
                    entity_nodes = []
                    for entity in entities:
                        normalized = " ".join(
                            unicodedata.normalize("NFKC", entity.label).casefold().split()
                        )
                        entity_node = node(entity.kind, normalized)
                        support = {
                            "kind": "text",
                            "chunk_id": cid,
                            "text_revision_id": tid,
                            "start_offset": chunk["start_offset"] + entity.start,
                            "end_offset": chunk["start_offset"] + entity.end,
                        }
                        label(
                            entity_node,
                            entity.label,
                            {k: str(v) if isinstance(v, UUID) else v for k, v in support.items()},
                            deps,
                        )
                        entity_nodes.append(entity_node)
                    for claim in claims:
                        source = (
                            paper
                            if claim.source == "asset"
                            else chunk_node
                            if claim.source == "chunk"
                            else entity_nodes[int(claim.source)]
                        )
                        support = {
                            "kind": "text",
                            "chunk_id": cid,
                            "text_revision_id": tid,
                            "start_offset": chunk["start_offset"] + claim.start,
                            "end_offset": chunk["start_offset"] + claim.end,
                        }
                        edge(source, entity_nodes[claim.target], claim.predicate, support, deps)
                conn.execute(
                    graph_extractions.insert().values(
                        project_id=project_id,
                        view_id=view_id,
                        chunk_id=cid,
                        extractor_revision=storage_revision(report)
                        if mention_format
                        else "single-slice-partial-v1",
                        result_digest=proposal_digest,
                        validation_report=report,
                        dependencies=deps,
                    )
                )
            graph_digest = seal_graph_view(
                conn,
                project_id,
                view_id,
                chunk_ids,
                (live_base.fragments if live_base else {})
                | {item["chunk"]["id"]: item["text"] for item in actual},
                build_profile=vector["profile"],
            )
            live["graph_build"] = {
                "view_id": str(view_id),
                "digest": graph_digest,
                "vector_view_id": vector["view_id"],
                "profile_id": vector["profile_id"],
                "dependency_digest": dependency_digest,
            }
            if datetime.fromisoformat(live["lease_until"]) <= datetime.now(UTC):
                raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
            live["graph_build_claim"]["state"] = "succeeded"
            from rpb.adapters.runs import persist

            persist(conn, live)
            return copy.deepcopy(live["graph_build"])
    except BaseException as failure:
        try:
            record_failure(
                store,
                actor,
                project_id,
                run_id,
                attempt_id,
                "graph_build_claim",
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
