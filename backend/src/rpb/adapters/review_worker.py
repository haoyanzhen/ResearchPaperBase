"""Generate Review proposals against a task's immutable Project knowledge binding."""

import json
from contextlib import contextmanager
from dataclasses import replace
from uuid import UUID

from rpb.adapters import review_generation as g
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.knowledge_evidence import register
from rpb.adapters.knowledge_query_evidence import pack_ranked_evidence
from rpb.adapters.knowledge_query_reader import read_published_query
from rpb.adapters.knowledge_query_scope import dependency_allowed, read_scope, vector_candidates
from rpb.adapters.llm_provider import ProviderFailure
from rpb.adapters.search_terms import load
from rpb.modules.knowledge.domain.query_embedding import embed_query
from rpb.modules.knowledge.domain.retrieval import retrieve_graph


def _json(value):
    return json.dumps(value, ensure_ascii=False)


class ReviewWorker:
    def __init__(self, store, file_root, embedding, provider):
        self.store = store
        self.files = ImmutableFileStore(file_root)
        self.embedding = embedding
        self.provider = provider

    def run_once(self):
        job = self.store.claim()
        if job is None:
            return False
        try:
            self.execute(job)
        except Exception as error:
            self.store.fail(job, getattr(error, "code", "PROVIDER_RESPONSE_INVALID"))
        return True

    def execute(self, job):
        actor, version = UUID(job["owner_id"]), UUID(job["knowledge_version_id"])
        model, config = job["model_selection"]["model_id"], job["config"]
        brief = {k: job[k] for k in ("topic", "scope", "requirements")}
        chapter = job["operation"] == "chapter"
        if not chapter and job["operation"] != "outline":
            raise ValueError("Unsupported Review task")
        query = "\n".join(x for x in brief.values() if x)
        if chapter:
            confirmed = job["outline"]
            plan = next(p for p in confirmed["chapters"] if p["id"] == job["chapter_id"])
            brief["confirmed_outline"] = {
                "title": confirmed["title"],
                "abstract_prompt": confirmed["abstract_prompt"],
                "chapters": [
                    {k: p[k] for k in ("title", "type", "key_points")}
                    for p in confirmed["chapters"]
                ],
            }
            brief["assigned_chapter"] = {k: plan[k] for k in ("title", "type", "key_points")}
            query = "\n".join([query, plan["title"], *plan["key_points"]])
        with self.store.permit(job) as (conn, project, secret):
            pid = project["id"]
            data = read_published_query(
                conn, self.files, project, actor, load(conn, project), version
            )

        def scope(conn, project):
            state = load(conn, project)
            current = read_scope(conn, project, actor, state, data.vector_view, data.graph_view)
            # Count calls may send any ranking candidate, before the final package exists.
            if not (
                data.scope.chunk_ids <= current.chunk_ids
                and data.scope.edge_ids <= current.edge_ids
                and data.scope.node_ids <= current.node_ids
                and data.scope.label_ids <= current.label_ids
                and data.scope.support_ids <= current.support_ids
            ):
                raise ProviderFailure("STATE_OPERATION_NOT_ALLOWED")
            return current

        @contextmanager
        def permit(*, derived=False):
            with self.store.permit(job, include_submission=derived) as (conn, project, current):
                if current != secret:
                    raise ProviderFailure("CONFIG_SECRET_UNAVAILABLE")
                scope(conn, project)
                yield

        ranking = []
        trace = {}
        if data.chunks:
            with self.embedding(permit) as embedder:
                if embedder.profile != data.embedding_profile:
                    raise ValueError("Query embedding profile mismatch")
                vector, _ = embed_query(query, embedder)
            with self.store.permit(job) as (conn, project, _):
                scope(conn, project)
                candidates = vector_candidates(
                    conn,
                    pid,
                    data.vector_view,
                    data.embedding_profile["profile_id"],
                    data.scope,
                    vector,
                )
            ranking, trace = retrieve_graph(query, data.chunks, candidates, data.nodes, data.edges)
        system = g.CHAPTER if chapter else g.OUTLINE
        capacity = self.provider.capacity(
            config,
            model,
            (),
            _json(brief),
            secret=secret,
            authorize=permit,
            system=system,
        )

        def projected_count(items):
            labelled = g.label_passages(items, data.citation_documents)
            return capacity.count_request(g.model_sources(items, labelled))

        # Graph-guided ranking selects original passages. Only their original text and
        # selectable ranges, not graph-generated relationships, go to the writing model.
        packed = pack_ranked_evidence(
            pid,
            data,
            [replace(hit, paths=()) for hit in ranking],
            replace(capacity, count_request=projected_count),
            8192,
        )
        passages = g.label_passages(packed.items, data.citation_documents)
        sources = g.model_sources(packed.items, passages)
        dependencies = dict(job["input_dependencies"]["source_revisions"])
        text_ids = {p.reference["target"]["text_revision_id"] for p in passages.values()}
        for row in data.chunk_rows.values():
            if str(row["text_revision_id"]) in text_ids:
                dependencies.update(row["dependencies"]["source_revisions"])
        lineage = {"source_ids": sorted(dependencies), "source_revisions": dependencies}

        # After packing, only the actual registered input closure needs to remain usable.
        # Unrelated sources becoming restricted cannot invalidate these chapter excerpts.
        @contextmanager
        def dispatch(derived):
            with self.store.permit(job, include_submission=derived) as (conn, project, current):
                if current != secret:
                    raise ProviderFailure("CONFIG_SECRET_UNAVAILABLE")
                exempt = () if derived else job["submission_source_ids"]
                needed = {k: v for k, v in dependencies.items() if k not in exempt}
                if needed and not dependency_allowed(
                    {"source_ids": list(needed), "source_revisions": needed},
                    load(conn, project),
                    actor,
                    project,
                ):
                    raise ProviderFailure("STATE_OPERATION_NOT_ALLOWED")
                yield

        def ask(prompt, context, *, derived=False):
            return self.provider.review_proposal(
                config,
                model,
                secret,
                _json(context),
                sources,
                lambda: dispatch(derived),
                prompt,
            )

        citations = []
        if chapter:
            draft = g.ChapterDraft.model_validate(ask(g.CHAPTER, brief))
            markdown, citations = g.render_chapter(draft, passages)
            assessment = g.Assessment.model_validate(
                ask(g.CHAPTER_ASSESS, {"brief": brief, "chapter": draft.model_dump()}, derived=True)
            )
            proposal = {
                "markdown": markdown,
                "evidence": [c["evidence"] for c in citations],
                "review_issues": [i.model_dump() for i in assessment.issues],
            }
        else:
            outline = g.Outline.model_validate(ask(g.OUTLINE, brief))
            assessment = g.OutlineAssessment.model_validate(
                ask(g.OUTLINE_ASSESS, {"brief": brief, "draft": outline.model_dump()}, derived=True)
            )
            proposal = g.finish_outline(outline, assessment, bool(sources))

        def validate(conn, project):
            if not dependency_allowed(lineage, load(conn, project), actor, project):
                raise ProviderFailure("STATE_OPERATION_NOT_ALLOWED")
            register(conn, pid, version, packed.items)
            register(conn, pid, version, citations)

        proposal["evidence_context"] = {
            "project_id": str(pid),
            "knowledge_version_id": str(version),
            "manifest_digest": data.manifest_digest,
            "query": query,
            "evidence_ids": [i["evidence"]["id"] for i in packed.items],
            "citation_ids": [c["evidence"]["id"] for c in citations],
            "retrieval_trace": trace,
            "knowledge_scope_limited": data.scope.limited,
            "budget_limited": packed.budget_limited,
            "tokenizer_revision": capacity.tokenizer_revision,
            "evidence_tokens": packed.used_tokens,
        }
        proposal["input_dependencies"] = lineage
        self.store.finish(job, proposal, validate=validate)
