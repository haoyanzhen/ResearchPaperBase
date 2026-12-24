"""Generate Review proposals against a task's immutable Project knowledge binding."""

import json
from contextlib import contextmanager
from dataclasses import replace
from typing import Any, Protocol
from uuid import UUID

from pydantic import ValidationError

from rpb.adapters import review_generation as g
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.knowledge_evidence import paper, register, resolve
from rpb.adapters.knowledge_query_evidence import pack_ranked_evidence
from rpb.adapters.knowledge_query_reader import read_published_query
from rpb.adapters.knowledge_query_scope import dependency_allowed, read_scope, vector_candidates
from rpb.adapters.llm_provider import ProviderFailure
from rpb.adapters.review_citations import PAPER_PASSAGE, chapter_reference_map, paper_passage_labels
from rpb.adapters.review_final import (
    assemble_body,
    bibliography,
    final_markdown,
    manuscript_citation_numbers,
    plain_component,
)
from rpb.adapters.review_protection import review_access_continued, review_access_snapshot
from rpb.adapters.search_terms import load
from rpb.modules.knowledge.domain.evidence_budget import GenerationCapacity
from rpb.modules.knowledge.domain.query_embedding import embed_query
from rpb.modules.knowledge.domain.retrieval import retrieve_graph


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)


class ReviewModel(Protocol):
    """Review needs request accounting and structured proposals, independent of chat turns."""

    def capacity(
        self, config, model, history, query, *, secret, authorize, system
    ) -> GenerationCapacity: ...

    def review_proposal(
        self, config, model, secret, query, sources, authorize, system
    ) -> dict[str, Any]: ...


def write_chapter(ask, brief, passages, secret):
    candidates = []
    for prompt in (g.CHAPTER, g.CHAPTER_RETRY):
        try:
            raw = ask(prompt, brief)
        except g.IncompleteChapter as error:
            candidates.append(error.partial)
            if error.interrupted:
                break
            continue
        except ProviderFailure as error:
            if candidates and error.code == "PROVIDER_TIMEOUT":
                break
            raise
        try:
            draft = g.ChapterDraft.model_validate(raw)
        except ValidationError:
            candidates.append(raw)
            continue
        try:
            markdown, citations = g.render_chapter(draft, passages)
        except ValueError:
            if prompt == g.CHAPTER:
                raise
            candidates.append(raw)
            break
        return (
            draft,
            {
                "markdown": markdown,
                "citation_format": PAPER_PASSAGE,
                "evidence": [c["evidence"] for c in citations],
                "review_issues": [],
            },
            citations,
        )
    preview, citations = g.best_chapter_preview(candidates, passages, secret)
    return None, preview, citations


class ReviewWorker:
    def __init__(self, store, file_root, embedding, provider: ReviewModel):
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
        if job["operation"] in {"finalize", "final_review", "final_components"}:
            self.execute_final(job)
            return
        actor, version = UUID(job["owner_id"]), UUID(job["knowledge_version_id"])
        model, config = job["model_selection"]["model_id"], job["config"]
        brief = {k: job[k] for k in ("topic", "scope", "requirements")}
        review = job["operation"] == "chapter_review"
        outline_review = job["operation"] == "outline_review"
        chapter = job["operation"] == "chapter" or review
        if not chapter and not outline_review and job["operation"] != "outline":
            raise ValueError("Unsupported Review task")
        query = "\n".join(x for x in brief.values() if x)
        if outline_review:
            outline = job["outline"]
            plans = [
                {key: plan[key] for key in ("title", "type", "order", "required", "key_points")}
                for plan in outline["chapters"]
            ]
            brief["draft"] = {
                "title": outline["title"],
                "abstract_prompt": outline["abstract_prompt"],
                "chapters": plans,
            }
            query = "\n".join([query, outline["title"], *(plan["title"] for plan in plans)])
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
            if review:
                subject = job["review_subject"]
                brief["saved_markdown"] = subject["content"]["content"]
                brief["original_citations"] = []
                for label, ref in chapter_reference_map(subject).items():
                    original = resolve(
                        conn, self.files, pid, UUID(ref["knowledge_version_id"]), UUID(ref["id"])
                    )
                    brief["original_citations"].append(
                        {
                            "marker": f"[{label}]",
                            "knowledge_version_id": ref["knowledge_version_id"],
                            "text_source_kind": original["text_source_kind"],
                            "excerpt": original["excerpt"],
                        }
                    )
            read_materials = load(conn, project)
            data = read_published_query(conn, self.files, project, actor, read_materials, version)
            scope_ids = (
                {
                    identity
                    for row in data.chunk_rows.values()
                    for identity in row["dependencies"]["source_revisions"]
                }
                if review or outline_review
                else set()
            )
            scope_access = (
                review_access_snapshot(read_materials, actor, project, scope_ids)
                if (review or outline_review) and scope_ids
                else None
            )

        def scope(conn, project):
            state = load(conn, project)
            if scope_access and not review_access_continued(scope_access, state, actor, project):
                raise ProviderFailure("STATE_OPERATION_NOT_ALLOWED")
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
        system = (
            g.OUTLINE_ASSESS
            if outline_review
            else g.CHAPTER_REVIEW
            if review
            else g.CHAPTER
            if chapter
            else g.OUTLINE
        )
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

        # The writing model receives text-ranked passages and their selectable ranges.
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
        packed_ids = scope_ids.intersection(dependencies)
        packed_access = (
            review_access_snapshot(read_materials, actor, project, packed_ids)
            if packed_ids
            else None
        )

        # After packing, only the actual registered input closure needs to remain usable.
        # Unrelated sources becoming restricted cannot invalidate these chapter excerpts.
        @contextmanager
        def dispatch(derived):
            with self.store.permit(job, include_submission=derived) as (conn, project, current):
                if current != secret:
                    raise ProviderFailure("CONFIG_SECRET_UNAVAILABLE")
                exempt = () if derived else job["submission_source_ids"]
                needed = {k: v for k, v in dependencies.items() if k not in exempt}
                materials = load(conn, project)
                if packed_access and not review_access_continued(
                    packed_access, materials, actor, project
                ):
                    raise ProviderFailure("STATE_OPERATION_NOT_ALLOWED")
                if needed and not dependency_allowed(
                    {"source_ids": list(needed), "source_revisions": needed},
                    materials,
                    actor,
                    project,
                ):
                    raise ProviderFailure("STATE_OPERATION_NOT_ALLOWED")
                yield

        def ask(prompt: str, context: dict[str, Any], *, derived: bool = False) -> object:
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
        omission_locations = []
        proposal: dict[str, Any]
        if outline_review:
            outline_assessment = g.OutlineAssessment.model_validate(ask(system, brief))
            proposal = {
                "chapters": g.assessed_chapters(plans, outline_assessment, bool(sources)),
                "review_issues": [item.model_dump() for item in outline_assessment.issues],
            }
        elif review:
            assessment = g.ChapterAssessment.model_validate(ask(system, brief))
            issues, omission_locations = assessment.grounded_issues(passages)
            proposal = {"review_issues": issues}
        elif chapter:
            draft, proposal, citations = write_chapter(ask, brief, passages, secret)
            if draft is not None:
                # Only the automatic critique is optional. Dispatch authorization and
                # the normal fenced commit still apply to the rendered chapter.
                try:
                    raw = ask(g.CHAPTER_ASSESS, g.assessment_context(brief, draft), derived=True)
                except ProviderFailure as error:
                    if error.code not in {
                        "PROVIDER_RESPONSE_INVALID",
                        "PROVIDER_TIMEOUT",
                        "PROVIDER_RATE_LIMITED",
                        "CONFIG_CONNECTION_FAILED",
                    }:
                        raise
                    proposal["review_incomplete"] = True
                else:
                    try:
                        critique = g.ChapterAssessment.model_validate(raw)
                        proposal["review_issues"], omission_locations = critique.grounded_issues(
                            passages
                        )
                    except ValueError:
                        proposal["review_incomplete"] = True
        else:
            outline = g.Outline.model_validate(ask(g.OUTLINE, brief))
            assessment = g.OutlineAssessment.model_validate(
                ask(g.OUTLINE_ASSESS, {"brief": brief, "draft": outline.model_dump()}, derived=True)
            )
            proposal = g.finish_outline(outline, assessment, bool(sources))

        if job["operation"] in {"outline", "outline_review"}:
            selected = outline_assessment if outline_review else assessment
            proposal["outline_support_ids"], citations = g.outline_support_locations(
                selected, passages
            )

        def validate(conn, project):
            materials = load(conn, project)
            if (
                packed_access
                and not review_access_continued(packed_access, materials, actor, project)
            ) or not dependency_allowed(lineage, materials, actor, project):
                raise ProviderFailure("STATE_OPERATION_NOT_ALLOWED")
            register(conn, pid, version, packed.items)
            register(conn, pid, version, citations)
            register(conn, pid, version, omission_locations)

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
        if review or outline_review:
            proposal["evidence_context"]["retrieved_access"] = packed_access
        self.store.finish(job, proposal, validate=validate)

    def execute_final(self, job):
        model, config = job["model_selection"]["model_id"], job["config"]
        creating = job["operation"] == "finalize"
        if creating:
            body, references, _ = assemble_body(job["final_chapters"])
        else:
            final = job["review_final"]
            markdown, references = final["content"]["content"], final["references"]
        paper_passages = creating or final.get("citation_format") == PAPER_PASSAGE
        labels = paper_passage_labels(references) if paper_passages else []
        citations, publications = [], {}
        with self.store.permit(job) as (conn, project, secret):
            for number, ref in enumerate(references, start=1):
                version, asset = ref["knowledge_version_id"], ref["asset_id"]
                origin = resolve(conn, self.files, project["id"], UUID(version), UUID(ref["id"]))
                citations.append(
                    {
                        "number": int(labels[number - 1].split()[0]) if paper_passages else number,
                        **({"marker": f"[{labels[number - 1]}]"} if paper_passages else {}),
                        "knowledge_version_id": version,
                        "excerpt": origin["excerpt"],
                        "text_source_kind": origin["text_source_kind"],
                    }
                )
                key = (version, ref["asset_kind"], asset)
                if (
                    creating or "references" in job.get("components", ())
                ) and key not in publications:
                    if ref["asset_kind"] == "material":
                        from rpb.adapters.knowledge_evidence import material

                        metadata = material(conn, project["id"], UUID(version), UUID(asset))
                    else:
                        metadata = paper(conn, project["id"], UUID(version), UUID(asset))[
                            "metadata"
                        ]
                    publications[key] = publication_entry(metadata)

        @contextmanager
        def dispatch():
            with self.store.permit(job) as (_, _, current):
                if current != secret:
                    raise ProviderFailure("CONFIG_SECRET_UNAVAILABLE")
                yield

        def ask(system, value):
            return self.provider.review_proposal(
                config, model, secret, _json(value), [], dispatch, system
            )

        proposal = {"input_dependencies": job["input_dependencies"]}
        if job["operation"] == "final_components":
            replacements = {}
            if "abstract" in job["components"]:
                meta = g.FinalMetadata.model_validate(
                    ask(g.FINAL_METADATA, {"manuscript": markdown})
                )
                if not plain_component(meta.abstract):
                    raise ProviderFailure("PROVIDER_RESPONSE_INVALID")
                replacements["abstract"] = meta.abstract
            if "references" in job["components"]:
                replacements["references"] = bibliography(
                    references,
                    publications,
                    manuscript_citation_numbers(
                        markdown, valid_labels=set(labels) if paper_passages else None
                    ),
                    paper_passages=paper_passages,
                )
            self.store.finish(job, dict(proposal, components=replacements))
            return
        if creating:
            publication_list = bibliography(references, publications, paper_passages=True)
            meta = g.FinalMetadata.model_validate(
                ask(g.FINAL_METADATA, {"manuscript": body})
            ).model_dump()
            for text in [meta["abstract"], *meta["keywords"]]:
                if not plain_component(text):
                    raise ProviderFailure("PROVIDER_RESPONSE_INVALID")
            markdown = final_markdown(job["outline"]["title"], body, meta, publication_list)
            proposal.update(
                metadata=meta, bibliography=publication_list, reviewed_markdown=markdown
            )
        assessment = g.Assessment.model_validate(
            ask(g.FINAL_REVIEW, {"manuscript": markdown, "original_citations": citations})
        )
        proposal["review_issues"] = [issue.model_dump() for issue in assessment.issues]
        if any("\x00" in value for issue in proposal["review_issues"] for value in issue.values()):
            raise ProviderFailure("PROVIDER_RESPONSE_INVALID")
        self.store.finish(job, proposal)


def publication_entry(metadata):
    authors = ", ".join(metadata.get("authors") or [])
    year = metadata.get("year")
    prefix = f"{authors} ({year})" if authors and year else authors or (str(year) if year else "")
    title = metadata["title"]
    return (f"{prefix}. {title}" if prefix else title, metadata.get("doi"))
