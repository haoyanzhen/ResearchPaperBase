"""Research execution with fenced reads, dispatch, partial output and acceptance."""

import copy
import secrets
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import sqlalchemy as sa
from cryptography.fernet import InvalidToken

from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.knowledge_baseline_papers import content_digest
from rpb.adapters.knowledge_evidence import register
from rpb.adapters.knowledge_query_evidence import pack_ranked_evidence
from rpb.adapters.knowledge_query_reader import read_published_query
from rpb.adapters.knowledge_query_scope import dependency_allowed, read_scope, vector_candidates
from rpb.adapters.llm import event_record, public_error
from rpb.adapters.llm_provider import ProviderFailure
from rpb.adapters.project import projects
from rpb.adapters.research_agent import ResearchAgent
from rpb.adapters.research_citation_sources import bind_citation_documents
from rpb.adapters.research_dispatch import Dispatch, close_unknown, enabled
from rpb.adapters.research_inputs import question_dependency, read_history
from rpb.adapters.research_observation import for_packing, measure, observed_turn
from rpb.adapters.research_provider import CitedAnswer
from rpb.adapters.research_tables import sessions
from rpb.adapters.research_turn_tables import turns
from rpb.adapters.research_turns import attempt_url, stamp
from rpb.adapters.search_term_worker import TermWorker
from rpb.adapters.search_terms import load
from rpb.modules.knowledge.domain.query_embedding import embed_query
from rpb.modules.knowledge.domain.retrieval import retrieve_graph


def merge_rankings(previous, additional):
    """Use the strongest text RRF score per chunk. Repeated hits get no extra votes."""
    best = {hit.id: hit for hit in previous}
    for hit in additional:
        if hit.id not in best or hit.score > best[hit.id].score:
            best[hit.id] = hit
    return sorted(best.values(), key=lambda hit: (-hit.score, hit.id))


class ScopeChanged(RuntimeError):
    pass


class ResearchWorker:
    def __init__(self, store: Any, file_root: Any, embedding: Any, provider: Any) -> None:
        self.store, self.embedding, self.provider = store, embedding, provider
        self.files = ImmutableFileStore(file_root)

    def lock_row(self, conn: Any, identity: UUID) -> tuple[Any, dict[str, Any]]:
        TermWorker.lock(conn)
        pid = conn.scalar(sa.select(turns.c.project_id).where(turns.c.id == identity))
        project = (
            conn.execute(sa.select(projects).where(projects.c.id == pid).with_for_update())
            .mappings()
            .one_or_none()
        )
        row = (
            conn.execute(sa.select(turns).where(turns.c.id == identity).with_for_update())
            .mappings()
            .one_or_none()
        )
        if project is None or row is None:
            raise ProviderFailure("PERMISSION_RESOURCE_UNAVAILABLE")
        return project, copy.deepcopy(dict(row))

    def check(self, conn: Any, project: Any, row: Any, execution: str) -> str:
        data = row["payload"]
        if (
            row["status"] != "running"
            or data["execution_attempt_id"] != execution
            or datetime.fromisoformat(data["lease_until"]) <= datetime.now(UTC)
            or project["status"] != "active"
            or project["owner_id"] != row["owner_id"]
            or project["authority_epoch"] != data["authority_epoch"]
            or not self.store.terms.llm.permitted_actor(conn, row["owner_id"])
        ):
            raise ProviderFailure("PERMISSION_RESOURCE_UNAVAILABLE")
        session = conn.scalar(
            sa.select(sessions.c.status).where(sessions.c.id == row["session_id"])
        )
        if session != "active":
            raise ProviderFailure("STATE_OPERATION_NOT_ALLOWED")
        _, config = self.store.terms.model(conn, row["owner_id"], data["model_selection"])
        if any(
            config["data"][k] != data["config"][k]
            for k in ("provider", "base_url", "protocol", "api_version")
        ):
            raise ProviderFailure("CONFIG_CONNECTION_FAILED")
        selection = data["model_selection"]
        llm = (
            self.store.terms.system_llm if selection["source"] == "system" else self.store.terms.llm
        )
        try:
            return llm.cipher.decrypt(config["secret_ciphertext"]).decode()
        except InvalidToken, UnicodeError, AttributeError:
            raise ProviderFailure("CONFIG_SECRET_UNAVAILABLE") from None

    @staticmethod
    def persist(conn: Any, row: Any, status: str, **changes: Any) -> None:
        now, revision = datetime.now(UTC), uuid4()
        data = row["payload"]
        if status in ("failed", "cancelled"):
            close_unknown(data)
        event_kind = changes.pop("event_kind", None)
        event_payload = changes.pop("event_payload", None)
        data.update(changes, revision=str(revision), updated_at=stamp(now))
        if status in {"succeeded", "failed", "cancelled"}:
            data["finished_at"] = stamp(now)
        business = {
            "target_type": "research_response_attempt",
            "target_id": str(row["attempt_id"]),
            "state": status,
            "revision": str(revision),
        }
        final = status in {"succeeded", "failed", "cancelled"}
        results = (
            [
                {
                    "type": "research_response_attempt",
                    "id": str(row["attempt_id"]),
                    "url": attempt_url(row),
                }
            ]
            if status == "succeeded"
            else []
        )
        if status == "failed":
            data["events"].append(
                {
                    **event_record(status, revision, now),
                    "event_type": "error",
                    "event_payload": {"error": data["error"]},
                }
            )
        data["events"].append(
            {
                **event_record(status, revision, now),
                "event_type": event_kind or ("done" if final else "status"),
                "event_payload": event_payload
                or (
                    {"execution_status": status, "result_refs": results}
                    if final
                    else {
                        "execution_status": status,
                        "stage": data.get("stage", "retrieval"),
                        "business_state": business,
                    }
                ),
            }
        )
        conn.execute(
            turns.update().where(turns.c.id == row["id"]).values(status=status, payload=data)
        )
        conn.execute(
            sessions.update()
            .where(sessions.c.id == row["session_id"])
            .values(revision=uuid4(), updated_at=now)
        )

    @contextmanager
    def permit(
        self,
        identity: UUID,
        execution: str,
        secret: str,
        *,
        scope: Any = None,
        inputs: dict[str, str] | None = None,
    ) -> Any:
        with self.store.account.engine.begin() as conn:
            with measure("permit"):
                project, row = self.lock_row(conn, identity)
                if self.check(conn, project, row, execution) != secret:
                    raise ProviderFailure("CONFIG_SECRET_UNAVAILABLE")
                state = load(conn, project)
                read_history(conn, project, row, state)
                if scope is not None:
                    current = read_scope(
                        conn, project, row["owner_id"], state, scope.vector_view, scope.graph_view
                    )
                    if current.digest != scope.scope.digest:
                        raise ScopeChanged()
                if inputs:
                    # Only this command's own direct question has the submission exception.
                    historical = {
                        sid: rev
                        for sid, rev in inputs.items()
                        if sid != str(row["user_message_id"])
                    }
                    if historical and not dependency_allowed(
                        {"source_ids": list(historical), "source_revisions": historical},
                        state,
                        row["owner_id"],
                        project,
                    ):
                        raise ProviderFailure("STATE_OPERATION_NOT_ALLOWED")
                if row["payload"].get("research_strategy", "B") != "B":
                    enabled()
            yield conn, row

    def run_once(self) -> bool:
        with self.store.account.engine.begin() as conn:
            TermWorker.lock(conn)
            expired = conn.scalar(
                sa.select(turns.c.id)
                .where(
                    turns.c.status == "running",
                    turns.c.payload["lease_until"].astext < stamp(datetime.now(UTC)),
                )
                .order_by(turns.c.created_at)
                .limit(1)
            )
            if expired is not None:
                _, stale = self.lock_row(conn, expired)
                if stale["status"] == "running" and datetime.fromisoformat(
                    stale["payload"]["lease_until"]
                ) <= datetime.now(UTC):
                    self.persist(
                        conn,
                        stale,
                        "failed",
                        error={
                            **public_error("PROVIDER_RESULT_UNKNOWN"),
                            "message": "执行中断，未采纳部分回复。",
                        },
                    )
                return True
            identity = conn.scalar(
                sa.select(turns.c.id)
                .where(turns.c.status == "queued")
                .order_by(turns.c.created_at, turns.c.id)
                .limit(1)
            )
            if identity is None:
                return False
            project, row = self.lock_row(conn, identity)
            now = datetime.now(UTC)
            execution = row["payload"]["execution_attempt_id"]
            self.persist(
                conn,
                row,
                "running",
                execution_attempt_id=execution,
                started_at=stamp(now),
                lease_until=stamp(now + timedelta(hours=2)),
            )
        try:
            self.execute(identity, execution)
        except Exception as error:
            self.fail(identity, execution, error)
        return True

    @observed_turn
    def execute(self, identity: UUID, execution: str) -> None:
        deciding = False
        for retry in range(3):
            try:
                with self.store.account.engine.begin() as conn:
                    project, row = self.lock_row(conn, identity)
                    secret = self.check(conn, project, row, execution)
                    state = load(conn, project)
                    history, dependencies = read_history(conn, project, row, state)
                    with measure("knowledge_read"):
                        data = read_published_query(
                            conn,
                            self.files,
                            project,
                            row["owner_id"],
                            state,
                            row["knowledge_version_id"],
                        )
                    dependencies.update(question_dependency(row)["source_revisions"])
                    notices = (
                        [{"reason": "available_subset", "message": "当前权限限制了可用资料范围。"}]
                        if data.scope.limited
                        else []
                    )
                    row["payload"]["material_use_notices"] = notices
                    if not data.chunks and not row["payload"].get("continue_without_evidence"):
                        self.persist(
                            conn,
                            row,
                            "waiting_user",
                            retrieval_status="empty",
                            no_evidence=True,
                            confirmation_token=secrets.token_urlsafe(32),
                            stage="waiting_user",
                        )
                        return

                strategy = row["payload"].get("research_strategy", "B")
                provider = self.provider
                agent = None
                dispatch = None
                if strategy in ("B+", "E"):
                    deciding = True
                    provider = copy.copy(self.provider)
                    dispatch = Dispatch(
                        self, row, execution, data.scope, dependencies, provider.http
                    )
                    provider.http = dispatch
                    agent = ResearchAgent(
                        provider,
                        strategy,
                        row["payload"]["config"],
                        row["payload"]["model_selection"]["model_id"],
                        secret,
                        history,
                        row["text"],
                    )

                    agent.advisory = (
                        strategy == "E" and row["payload"].get("delivery_mode") == "advisory"
                    )
                    if agent.advisory:
                        agent.constraint = row["payload"].get("agent_constraint", "strict")
                    if row["payload"].get("continue_without_evidence"):
                        agent = None

                @measure("embedding")
                def embed(query):
                    with self.embedding(
                        lambda: self.permit(
                            identity, execution, secret, scope=data, inputs=dependencies
                        )
                    ) as embedder:
                        if embedder.profile != data.embedding_profile:
                            raise ValueError("query embedding profile mismatch")
                        return embed_query(query, embedder)

                @measure("search")
                def search(query):
                    query_vector, windows = (
                        dispatch.embedding(query, data.embedding_profile, lambda: embed(query))
                        if dispatch
                        else embed(query)
                    )
                    with self.store.account.engine.begin() as conn:
                        project, current = self.lock_row(conn, identity)
                        self.check(conn, project, current, execution)
                        scope = read_scope(
                            conn,
                            project,
                            row["owner_id"],
                            load(conn, project),
                            data.vector_view,
                            data.graph_view,
                        )
                        if scope.digest != data.scope.digest:
                            raise ScopeChanged()
                        vector = vector_candidates(
                            conn,
                            project["id"],
                            data.vector_view,
                            data.embedding_profile["profile_id"],
                            data.scope,
                            query_vector,
                        )
                    hits, counts = retrieve_graph(
                        query, data.chunks, vector, data.nodes, data.edges
                    )
                    return hits, counts, windows

                if not row["payload"].get("continue_without_evidence"):
                    ranking, trace, windows = search(row["text"])
                else:
                    ranking, trace, windows = [], {}, 0
                with self.store.account.engine.begin() as conn:
                    project, live = self.lock_row(conn, identity)
                    self.check(conn, project, live, execution)
                    self.persist(
                        conn,
                        live,
                        "running",
                        stage="packing" if agent else "generation",
                        retrieval_status="found" if ranking else "empty",
                    )
                audit = {
                    "model_id": row["payload"]["model_selection"]["model_id"],
                    "stage": "preparation",
                    "status": "checking",
                }

                def record_preparation(summary):
                    audit.update(summary)
                    self.record_capacity(identity, execution, trace, dict(audit))

                record_preparation({})
                try:
                    capacity = provider.capacity(
                        row["payload"]["config"],
                        row["payload"]["model_selection"]["model_id"],
                        history,
                        row["text"],
                        secret=secret,
                        authorize=lambda: self.permit(
                            identity, execution, secret, scope=data, inputs=dependencies
                        ),
                        record_capacity=record_preparation,
                    )
                    record_preparation(
                        {
                            "stage": "packing",
                            "count_revision": capacity.tokenizer_revision,
                            "context_limit": capacity.context_limit,
                            "output_reserve": capacity.output_reserve,
                            "max_output_tokens": capacity.max_output_tokens,
                            "safety_margin": capacity.safety_margin,
                        }
                    )
                    if (
                        strategy == "B"
                        and getattr(getattr(provider, "http", None), "streaming_chat", False)
                        is True
                    ):
                        capacity = replace(for_packing(capacity), ranked_path_prefix=False)
                    with measure("packing"):
                        packed = pack_ranked_evidence(project["id"], data, ranking, capacity, 8192)
                    record_preparation(
                        {
                            "status": "prepared",
                            "input_tokens": capacity.count_request(list(packed.items)),
                        }
                    )
                except (ProviderFailure, ValueError) as exc:
                    record_preparation(
                        {
                            "status": "rejected",
                            "reason": getattr(exc, "code", "capacity_unavailable"),
                        }
                    )
                    raise
                seen = {row["text"].strip().casefold()}
                followup = getattr(provider, "followup", None)
                planning_limit = 2
                if agent and agent.advisory:
                    planning_limit = {"free": 0, "guided": 1, "strict": 2}[agent.constraint]
                for step in range(planning_limit + 1):
                    # Keep dependencies even for passages displaced by a later search.
                    refs = {i["evidence"]["target"]["text_revision_id"] for i in packed.items}
                    for chunk in data.chunk_rows.values():
                        if str(chunk["text_revision_id"]) in refs:
                            dependencies.update(chunk["dependencies"]["source_revisions"])
                    if not packed.items or followup is None:
                        break
                    if step == planning_limit:
                        trace["followup_stop"] = "limit" if step else "stop"
                        if agent and agent.advisory:
                            agent.memory.stop = trace["followup_stop"]
                            if not step:
                                trace.update(followup_decisions=0, followup_searches=0)
                                agent.memory.questions = [dict(id="q1", need=row["text"], gap="")]
                        break
                    deciding = True
                    trace.update(followup_decisions=step + 1, followup_searches=step)

                    def permit_plan():
                        return self.permit(
                            identity, execution, secret, scope=data, inputs=dependencies
                        )

                    def record(summary):
                        if dispatch:
                            dispatch.record(summary)
                        self.record_capacity(identity, execution, trace, summary)

                    if agent and strategy == "E":
                        query = agent.plan(list(packed.items), permit_plan, record)
                    else:
                        query = followup(
                            row["payload"]["config"],
                            row["payload"]["model_selection"]["model_id"],
                            secret,
                            history,
                            row["text"],
                            list(packed.items),
                            permit_plan,
                            record,
                        )
                    if query is None or query.casefold() in seen:
                        trace["followup_stop"] = (
                            agent.memory.stop
                            if agent and strategy == "E"
                            else "stop"
                            if query is None
                            else "duplicate"
                        )
                        break
                    seen.add(query.casefold())
                    if agent:
                        with self.store.account.engine.begin() as conn:
                            project, live = self.lock_row(conn, identity)
                            self.check(conn, project, live, execution)
                            self.persist(conn, live, "running", stage="followup")
                    hits, counts, extra = search(query)
                    windows += extra
                    trace["followup_searches"] = step + 1
                    trace.setdefault("followup_counts", []).append(counts)
                    ranking = merge_rankings(ranking, hits)
                    with measure("packing"):
                        packed = pack_ranked_evidence(project["id"], data, ranking, capacity, 8192)
                if agent:
                    if not packed.items:
                        raise ProviderFailure("CONFIG_CONNECTION_FAILED")
                    if strategy == "B+":
                        agent.memory.steps = trace.get("followup_decisions", 0)
                        agent.memory.stop = trace["followup_stop"]
                    visible = agent.memory.observe(packed.items)
                    trace["agent_summary"] = agent.memory.summary(visible)
                if dispatch:
                    dispatch.collecting = False
                self.generate(
                    identity,
                    execution,
                    secret,
                    row,
                    history,
                    data,
                    packed,
                    dependencies,
                    trace,
                    windows,
                    agent,
                    dispatch,
                    provider,
                )
                return
            except ScopeChanged:
                if deciding or retry == 2:
                    raise ProviderFailure("STATE_REVISION_CONFLICT") from None

    @measure("audit_write")
    def record_capacity(self, identity, execution, trace, summary):
        if summary.get("stage", "").startswith("agent_"):
            trace.setdefault("agent_stages", []).append(summary)
        elif summary.get("stage") == "followup":
            trace.setdefault("followup_capacity", []).append(summary)
        elif summary.get("stage") in {
            "scientific_review",
            "scientific_correction",
            "citation_correction",
            "fallback_selection",
        }:
            trace.setdefault("scientific_generation_steps", []).append(summary)
        else:
            trace["generation_capacity"] = summary
        with self.store.account.engine.begin() as conn:
            project, live = self.lock_row(conn, identity)
            self.check(conn, project, live, execution)
            stage = {
                "agent_plan": "planning",
                "agent_synthesis": "synthesis",
                "agent_review": "reviewing",
                "agent_revision": "revising",
            }.get(summary.get("stage"), live["payload"]["stage"])
            self.persist(conn, live, "running", stage=stage, retrieval_trace=dict(trace))

    def generate(
        self,
        identity: UUID,
        execution: str,
        secret: str,
        row: Any,
        history: Any,
        data: Any,
        packed: Any,
        dependencies: Any,
        trace: Any,
        windows: int,
        agent=None,
        dispatch=None,
        provider=None,
    ) -> None:
        # Provider owns protocol formatting/token accounting; it must call the
        # supplied permit at its actual send boundary, not merely at preparation.
        if not agent:
            with self.permit(identity, execution, secret, scope=data, inputs=dependencies) as (
                conn,
                prepared,
            ):
                register(
                    conn, prepared["project_id"], prepared["knowledge_version_id"], packed.items
                )
                self.persist(
                    conn, prepared, "running", evidence=[i["evidence"] for i in packed.items]
                )
                for item in packed.items:
                    self.persist(
                        conn,
                        prepared,
                        "running",
                        event_kind="citation",
                        event_payload={"citation_ref": item["evidence"]},
                    )

        dispatched = False

        @contextmanager
        def authorize() -> Any:
            nonlocal dispatched
            with self.permit(
                identity, execution, secret, scope=data, inputs=dependencies
            ) as decision:
                conn, live = decision
                self.persist(
                    conn,
                    live,
                    "running",
                    dispatch_digest=content_digest(
                        {
                            "history": [
                                {
                                    "id": m.id,
                                    "role": m.role,
                                    "text": m.text,
                                    "version": m.knowledge_version_id,
                                }
                                for m in history
                            ],
                            "query": row["text"],
                            "evidence": list(packed.items),
                            "scope_digest": data.scope.digest,
                            "embedding_profile": data.embedding_profile,
                        }
                    ),
                )
                yield decision
            dispatched = True

        published_refs: set[str] = set()

        def publish(delta: str) -> None:
            # Metered answers must settle all receipts before any text can be released.
            # Publish sealed paragraphs separately, with a fresh permission check per commit.
            if dispatch and agent and agent.advisory and isinstance(delta, CitedAnswer):
                if len(delta) > 100000 or (secret and secret in delta):
                    raise ProviderFailure("PROVIDER_RESPONSE_INVALID")
                # A warning belongs to the last paragraph, never a stand-alone answer.
                parts = delta.split("\n", agent.delivery_summary["paragraphs"] - 1)
                for i, part in enumerate(parts):
                    commit_delta(CitedAnswer(("\n" if i else "") + part, delta.citations))
            else:
                commit_delta(delta)

        def commit_delta(delta: str) -> None:
            if not dispatched:
                raise ProviderFailure("PROVIDER_RESPONSE_INVALID")
            if not isinstance(delta, str) or len(delta) > 100000:
                raise ProviderFailure("PROVIDER_RESPONSE_INVALID")
            if not delta:
                return
            with self.store.account.engine.begin() as conn:
                project, live = self.lock_row(conn, identity)
                if self.check(conn, project, live, execution) != secret:
                    raise ProviderFailure("CONFIG_SECRET_UNAVAILABLE")
                state = load(conn, project)
                read_history(conn, project, live, state)
                history_sources = {
                    sid: rev
                    for sid, rev in dependencies.items()
                    if sid != str(live["user_message_id"])
                }
                if history_sources and not dependency_allowed(
                    {"source_ids": list(history_sources), "source_revisions": history_sources},
                    state,
                    live["owner_id"],
                    project,
                ):
                    raise ProviderFailure("STATE_OPERATION_NOT_ALLOWED")
                if dispatch:
                    dispatch.verify(live)
                if (
                    read_scope(
                        conn,
                        project,
                        live["owner_id"],
                        state,
                        data.vector_view,
                        data.graph_view,
                    ).digest
                    != data.scope.digest
                ):
                    raise ProviderFailure("STATE_REVISION_CONFLICT")
                partial = live["payload"].get("partial_text", "") + delta
                if len(partial) > 1000000 or (secret and secret in partial):
                    raise ProviderFailure("PROVIDER_RESPONSE_INVALID")
                delta_payload = {"text": delta}
                if isinstance(delta, CitedAnswer):
                    fresh = [
                        item
                        for item in delta.citations
                        if item["evidence"]["id"] not in published_refs
                    ]
                    register(conn, project["id"], live["knowledge_version_id"], fresh)
                    for item in fresh:
                        published_refs.add(item["evidence"]["id"])
                        self.persist(
                            conn,
                            live,
                            "running",
                            event_kind="citation",
                            event_payload={"citation_ref": item["evidence"]},
                        )
                    live["payload"]["evidence"] = [item["evidence"] for item in delta.citations]
                    delta_payload["answer_citations"] = live["payload"]["evidence"]
                self.persist(
                    conn,
                    live,
                    "running",
                    partial_text=partial,
                    event_kind="delta",
                    event_payload=delta_payload,
                )

        def record(summary):
            if dispatch:
                dispatch.record(summary)
            self.record_capacity(identity, execution, trace, summary)

        with measure("generation"):
            text = (agent or provider or self.provider).generate(
                row["payload"]["config"],
                row["payload"]["model_selection"]["model_id"],
                secret,
                history,
                row["text"],
                bind_citation_documents(
                    packed.items,
                    data.citation_documents,
                    permit_pdf=lambda: self.permit(
                        identity, execution, secret, scope=data, inputs=dependencies
                    ),
                ),
                authorize,
                publish,
                record_capacity=record,
            )
        if (
            not dispatched
            or not isinstance(text, str)
            or not text.strip()
            or (secret and secret in text)
        ):
            raise ProviderFailure("PROVIDER_RESPONSE_INVALID")
        with self.store.account.engine.begin() as conn:
            project, live = self.lock_row(conn, identity)
            if self.check(conn, project, live, execution) != secret:
                raise ProviderFailure("CONFIG_SECRET_UNAVAILABLE")
            if dispatch:
                dispatch.verify(live)
            if (
                read_scope(
                    conn,
                    project,
                    live["owner_id"],
                    load(conn, project),
                    data.vector_view,
                    data.graph_view,
                ).digest
                != data.scope.digest
            ):
                raise ProviderFailure("STATE_REVISION_CONFLICT")
            if dispatch and agent:
                if agent.advisory:
                    trace["delivery_summary"] = agent.delivery_summary
                trace["agent_computations"] = agent.proofs
                trace["agent_summary"] = agent.memory.summary(agent.memory.observe(packed.items))
            if live["payload"].get("partial_text", "") != text:
                raise ProviderFailure("PROVIDER_RESPONSE_INVALID")
            state = load(conn, project)
            read_history(conn, project, live, state)
            historical = {
                sid: rev for sid, rev in dependencies.items() if sid != str(live["user_message_id"])
            }
            if historical and not dependency_allowed(
                {"source_ids": list(historical), "source_revisions": historical},
                state,
                live["owner_id"],
                project,
            ):
                raise ProviderFailure("STATE_OPERATION_NOT_ALLOWED")
            self.persist(
                conn,
                live,
                "succeeded",
                accepted_text=text,
                evidence_items=list(packed.items),
                retrieval_status="found" if packed.items else "empty",
                stage="completed",
                input_dependencies={
                    "source_ids": sorted(dependencies),
                    "source_revisions": dependencies,
                },
                retrieval_trace={
                    **trace,
                    "query_windows": windows,
                    "scope_limited": data.scope.limited,
                    "budget_limited": packed.budget_limited,
                    "selected_count": len(packed.items),
                },
            )

    def fail(self, identity: UUID, execution: str, error: Exception) -> None:
        with self.store.account.engine.begin() as conn:
            project, row = self.lock_row(conn, identity)
            if row["status"] != "running" or row["payload"]["execution_attempt_id"] != execution:
                return
            code = getattr(error, "code", "PROVIDER_RESPONSE_INVALID")
            self.persist(
                conn,
                row,
                "failed",
                retrieval_status=row["payload"].get("retrieval_status", "failed"),
                error={**public_error(code), "message": "研究回复未完成，请检查当前输入与配置。"},
                diagnostic_id=str(uuid4()),
            )
