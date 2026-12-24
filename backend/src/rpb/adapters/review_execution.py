"""Fenced execution and atomic Review proposal commits."""

import copy
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import sqlalchemy as sa
from cryptography.fernet import InvalidToken

from rpb.adapters.knowledge_evidence_tables import evidence
from rpb.adapters.knowledge_query_scope import dependency_allowed
from rpb.adapters.llm_provider import ProviderFailure
from rpb.adapters.project import projects
from rpb.adapters.research_turns import stamp
from rpb.adapters.review_citations import PAPER_PASSAGE, chapter_reference_map, citation_layout
from rpb.adapters.review_final import (
    assemble_body,
    final_citation_advice,
    final_markdown,
    preview_revision,
    replace_final_components,
    saved_bibliography,
)
from rpb.adapters.review_outline_edit import outline_assessment_record, retain_current_assessment
from rpb.adapters.review_outline_impact import outline_impact
from rpb.adapters.review_protection import (
    pending_chapter,
    protected,
    review_access_continued,
    review_issues,
    write_content,
)
from rpb.adapters.review_tables import runs, tasks
from rpb.adapters.search_terms import load
from rpb.modules.account_config.application.ports import AccountError


def record_chapter_omissions(conn, project_id, chapter, proposal, version):
    if not any(issue.get("omitted_evidence") for issue in proposal.get("review_issues", [])):
        return
    issues = chapter["review_history"][-1]["issues"]
    refs = chapter_reference_map(chapter)
    tokens, _ = citation_layout(chapter["content"]["content"])
    cited = {(refs[n]["asset_kind"], refs[n]["asset_id"]) for _, _, n in tokens if n in refs}
    packed = set(proposal.get("evidence_context", {}).get("evidence_ids", []))
    for issue, advice in zip(issues, proposal.get("review_issues", []), strict=True):
        for ref in advice.get("omitted_evidence", []):
            if ref.get("origin_evidence_id") not in packed:
                raise ValueError("Omission outside review evidence package")
            registered = conn.scalar(
                sa.select(evidence.c.body).where(
                    evidence.c.project_id == project_id,
                    evidence.c.knowledge_version_id == UUID(version),
                    evidence.c.id == UUID(ref["id"]),
                )
            )
            if registered != ref:
                raise ValueError("Unregistered omission evidence")
            if (ref["asset_kind"], ref["asset_id"]) not in cited:
                issue.setdefault("omitted_evidence", []).append(ref)


def append_chapter_review(chapter, proposal, version, now):
    identity = str(uuid4())
    chapter["review_history"].append(
        {
            "id": identity,
            "knowledge_version_id": version,
            "content_revision": chapter["revision"],
            **({"incomplete": True} if proposal.get("review_incomplete") else {}),
            "created_at": stamp(now),
            "issues": review_issues(
                proposal.get("review_issues", []),
                version,
                chapter["revision"],
                "chapter_assessment",
            ),
        }
    )
    return identity


def append_outline_review(
    state: dict[str, Any],
    proposal: dict[str, Any],
    version: str,
    now: datetime,
    deps: dict[str, Any],
) -> None:
    outline = state["outline"]
    history = retain_current_assessment(outline)
    for entry, assessed in zip(outline["chapters"], proposal["chapters"], strict=True):
        entry.update(support_summary=assessed["support_summary"], risk_codes=assessed["risk_codes"])
    identity = str(uuid4())
    outline.update(
        review_issues=review_issues(
            proposal["review_issues"], version, outline["revision"], "outline_assessment"
        ),
        assessment_required=False,
        assessment_id=identity,
    )
    history.append(outline_assessment_record(outline, identity, version, stamp(now)))
    state.setdefault("outline_review_dependencies", {})[identity] = deps
    accepted_risks = set((state.get("confirmation") or {}).get("risks", []))
    if outline["confirmed_revision"] and any(
        set(c["risk_codes"]) - accepted_risks for c in outline["chapters"]
    ):
        if state.get("confirmation"):
            state.setdefault("outline_confirmation_history", []).append(state.pop("confirmation"))
        outline["confirmed_revision"] = None


class ReviewExecution:
    def claim(self):
        from rpb.adapters.review import persist, row_for, update_task

        now = datetime.now(UTC)
        with self.account.engine.begin() as conn:
            expired = sa.and_(
                tasks.c.status == "running", tasks.c.data["lease_until"].astext < stamp(now)
            )
            candidate = conn.execute(
                sa.select(tasks.c.id, tasks.c.project_id)
                .where(sa.or_(tasks.c.status == "queued", expired))
                .order_by(tasks.c.created_at, tasks.c.id)
                .limit(1)
            ).first()
            if candidate is None:
                return None
            project = (
                conn.execute(
                    sa.select(projects)
                    .where(projects.c.id == candidate.project_id)
                    .with_for_update()
                )
                .mappings()
                .one()
            )
            row = row_for(conn, tasks, tasks.c.id == candidate.id)
            if row["status"] not in ("queued", "running"):
                return None
            run = row_for(conn, runs, runs.c.id == row["run_id"])
            if row["status"] == "running":
                if datetime.fromisoformat(row["data"]["lease_until"]) <= now:
                    update_task(conn, row, "failed", now, "PROVIDER_UNAVAILABLE")
                    persist(conn, run, now)
                return None
            row = update_task(conn, row, "running", now)
            try:
                self._check(conn, project, run, row)
            except (AccountError, ProviderFailure) as error:
                update_task(conn, row, "failed", now, error.code)
                persist(conn, run, now)
                return None
            data = run["data"]
            chapter = None
            if row["chapter_id"]:
                # Only admitted outline metadata and evidence are model inputs.
                # The existing chapter body is a protected write target.
                chapter = next(
                    c for c in data["outline"]["chapters"] if c["id"] == str(row["chapter_id"])
                )
            return {
                **{
                    k: str(row[k])
                    for k in (
                        "id",
                        "attempt_id",
                        "project_id",
                        "owner_id",
                        "run_id",
                        "knowledge_version_id",
                    )
                },
                "chapter_id": str(row["chapter_id"]) if row["chapter_id"] else None,
                "operation": row["operation"],
                **(
                    {"components": row["data"]["components"]}
                    if row["operation"] == "final_components"
                    else {}
                ),
                **{
                    k: row["data"][k]
                    for k in (
                        "model_selection",
                        "config",
                        "input_dependencies",
                        "submission_source_ids",
                    )
                },
                **{k: data[k] for k in ("topic", "scope", "requirements", "outline")},
                "chapter": chapter,
                **(
                    {"review_subject": copy.deepcopy(data["chapters"][str(row["chapter_id"])])}
                    if row["operation"] == "chapter_review"
                    else {}
                ),
                **(
                    {
                        "final_chapters": [
                            copy.deepcopy(data["chapters"][c["chapter_id"]])
                            for c in row["data"]["source_revisions"]["chapters"]
                        ]
                    }
                    if row["operation"] == "finalize"
                    else {"review_final": copy.deepcopy(data["finals"][row["data"]["final_id"]])}
                    if row["operation"] in {"final_review", "final_components"}
                    else {}
                ),
            }

    def _check(self, conn, project, run, row, include_submission=False):
        data = row["data"]
        if (
            row["status"] != "running"
            or datetime.fromisoformat(data["lease_until"]) <= datetime.now(UTC)
            or project["owner_id"] != row["owner_id"]
            or project["status"] != "active"
            or project["authority_epoch"] != data["authority_epoch"]
            or not self.terms.llm.permitted_actor(conn, row["owner_id"])
        ):
            raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
        state = run["data"]
        outline = state["outline"]
        if (outline and outline["revision"]) != data["outline_revision"]:
            raise AccountError("STATE_REVISION_CONFLICT", 412)
        if row["operation"] == "outline" and outline:
            if not data.get("outline_replacement"):
                raise AccountError("STATE_CONFIRMATION_REQUIRED", 409)
            current = outline_impact(
                run,
                row["owner_id"],
                "generate",
                row["knowledge_version_id"],
                {"model_selection": data["model_selection"]},
                project["authority_epoch"],
                state["chapters"],
            )
            if data["outline_replacement"] != current["impact_revision"]:
                raise AccountError("STATE_REVISION_CONFLICT", 412)
        if row["chapter_id"]:
            chapter = state["chapters"].get(str(row["chapter_id"]))
            if (
                not chapter
                or not outline["confirmed_revision"]
                or chapter["revision"] != data["chapter_revision"]
                or (
                    row["operation"] == "chapter"
                    and protected(chapter)
                    and (
                        data["overwrite_revision"] != chapter["revision"]
                        or data["approved_by"] != str(row["owner_id"])
                    )
                )
            ):
                raise AccountError("STATE_REVISION_CONFLICT", 412)
        if row["operation"] == "finalize":
            from rpb.adapters.review import verify_chapter_references

            sources = data["source_revisions"]
            if (
                not outline
                or outline["confirmed_revision"] != sources["outline_revision"]
                or preview_revision(state, sources) != data["previous_final_revision"]
            ):
                raise AccountError("STATE_REVISION_CONFLICT", 412)
            for item in sources["chapters"]:
                chapter = state["chapters"].get(item["chapter_id"])
                if (
                    not chapter
                    or item["revision"] != chapter["revision"]
                    or chapter["confirmed_revision"] != chapter["revision"]
                ):
                    raise AccountError("STATE_REVISION_CONFLICT", 412)
                verify_chapter_references(conn, project["id"], chapter)
        elif row["operation"] in {"final_review", "final_components"}:
            from rpb.adapters.review import verify_final_references

            final = state.get("finals", {}).get(data["final_id"])
            if (
                not final
                or (
                    row["operation"] == "final_components"
                    and state["current_final_id"] != final["id"]
                )
                or final["acceptance"] != "accepted"
                or final["revision"] != data["final_revision"]
            ):
                raise AccountError("STATE_REVISION_CONFLICT", 412)
            verify_final_references(conn, project["id"], final)
        deps = data["input_dependencies"]["source_revisions"]
        refs = {
            k: v
            for k, v in deps.items()
            if include_submission or k not in data["submission_source_ids"]
        }
        try:
            materials = load(conn, project)
            allowed = (
                not refs
                or dependency_allowed(
                    {"source_ids": list(refs), "source_revisions": refs},
                    materials,
                    row["owner_id"],
                    project,
                )
            ) and (
                (
                    row["operation"]
                    not in {
                        "chapter_review",
                        "outline_review",
                        "finalize",
                        "final_review",
                        "final_components",
                    }
                    and not data.get("outline_replacement")
                    and not (row["operation"] == "chapter" and "review_access" in data)
                )
                or review_access_continued(
                    data["review_access"], materials, row["owner_id"], project
                )
            )
        except ValueError:
            allowed = False
        if not allowed:
            raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
        store, config = self.terms.model(conn, row["owner_id"], data["model_selection"])
        if any(
            config["data"][k] != data["config"][k]
            for k in ("base_url", "provider", "protocol", "api_version")
        ):
            raise ProviderFailure("CONFIG_CONNECTION_FAILED")
        try:
            return store.cipher.decrypt(config["secret_ciphertext"]).decode()
        except InvalidToken, UnicodeError, AttributeError:
            raise ProviderFailure("CONFIG_SECRET_UNAVAILABLE") from None

    def _locked(self, conn, job):
        from rpb.adapters.review import row_for

        project = (
            conn.execute(
                sa.select(projects)
                .where(projects.c.id == UUID(job["project_id"]))
                .with_for_update()
            )
            .mappings()
            .one()
        )
        row = row_for(
            conn,
            tasks,
            sa.and_(
                tasks.c.id == UUID(job["id"]),
                tasks.c.project_id == project["id"],
                tasks.c.attempt_id == UUID(job["attempt_id"]),
            ),
        )
        run = row_for(conn, runs, runs.c.id == row["run_id"])
        return project, run, row

    @contextmanager
    def permit(self, job, *, include_submission=False):
        with self.account.engine.begin() as conn:
            project, run, row = self._locked(conn, job)
            secret = self._check(conn, project, run, row, include_submission)
            yield conn, project, secret

    def finish(self, job, proposal, *, validate=None):
        from rpb.adapters.review import persist, update_task

        with self.account.engine.begin() as conn:
            project, run, row = self._locked(conn, job)
            self._check(conn, project, run, row)
            if validate:
                validate(conn, project)
            now = datetime.now(UTC)
            state = run["data"]
            deps = proposal["input_dependencies"]
            if set(deps["source_revisions"]) != set(deps["source_ids"]) or not all(
                deps["source_revisions"].get(k) == v
                for k, v in row["data"]["input_dependencies"]["source_revisions"].items()
            ):
                raise ValueError("Incomplete review dependencies")
            refmap = {
                k: v
                for k, v in deps["source_revisions"].items()
                if k not in row["data"]["submission_source_ids"]
            }
            if refmap and not dependency_allowed(
                {"source_ids": list(refmap), "source_revisions": refmap},
                load(conn, project),
                row["owner_id"],
                project,
            ):
                raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
            version = str(row["knowledge_version_id"])
            if row["operation"] == "outline":
                revision = str(uuid4())
                entries = [
                    {**c, "id": str(uuid4()), "order": i}
                    for i, c in enumerate(proposal["chapters"])
                ]
                if not entries:
                    raise ValueError("Empty proposed outline")
                replacing = state["outline"] is not None
                if replacing:
                    previous = state["outline"]
                    state.setdefault("outline_history", []).append(
                        {
                            "outline": previous,
                            "dependencies": state["outline_dependencies"],
                        }
                    )
                    if receipt := state.pop("confirmation", None):
                        state.setdefault("outline_confirmation_history", []).append(receipt)
                    state.setdefault("retired_chapters", {}).update(state["chapters"])
                state["outline"] = {
                    "revision": revision,
                    "knowledge_version_id": version,
                    "content_state": "agent_draft",
                    "title": proposal["title"],
                    "abstract_prompt": proposal["abstract_prompt"],
                    "chapters": entries,
                    "review_issues": review_issues(
                        proposal.get("review_issues", []), version, revision, "outline_assessment"
                    ),
                    "confirmed_revision": None,
                    "trace": {
                        "actor_id": None,
                        "at": stamp(now),
                        "source_action": "Review.GenerateOutline",
                        "content_revision": revision,
                    },
                }
                if not replacing:
                    state["expanded_brief"] = proposal["expanded_brief"]
                    state["expanded_brief_dependencies"] = deps
                state["outline_dependencies"] = deps
                state["chapters"] = {c["id"]: pending_chapter(c) for c in entries}
            elif row["operation"] == "outline_review":
                append_outline_review(state, proposal, version, now, deps)
            elif row["operation"] == "chapter_review":
                chapter = state["chapters"][str(row["chapter_id"])]
                assessment = append_chapter_review(chapter, proposal, version, now)
                state.setdefault("chapter_review_dependencies", {})[assessment] = deps
            elif row["operation"] in {"finalize", "final_review", "final_components"}:
                self.finish_final(state, row, proposal, version, now, deps)
            else:
                chapter = state["chapters"][str(row["chapter_id"])]
                for ref in proposal["evidence"]:
                    registered = conn.scalar(
                        sa.select(evidence.c.body).where(
                            evidence.c.id == UUID(ref["id"]),
                            evidence.c.project_id == project["id"],
                            evidence.c.knowledge_version_id == row["knowledge_version_id"],
                        )
                    )
                    if registered != ref:
                        raise ValueError("Unregistered chapter evidence")
                if proposal.get("unverified"):
                    # The failed job and its readable preview commit atomically. Keep
                    # this outside chapters so it cannot enter confirmation or export.
                    state.setdefault("chapter_previews", {})[chapter["id"]] = {
                        "owner": str(row["owner_id"]),
                        "epoch": str(project["authority_epoch"]),
                        "dependencies": deps,
                        "draft": {
                            "task_id": str(row["id"]),
                            "knowledge_version_id": version,
                            "markdown": proposal["markdown"],
                            "evidence": proposal["evidence"],
                            "unverified_paragraphs": proposal["unverified_paragraphs"],
                        },
                    }
                    update_task(conn, row, "failed", now, "PROVIDER_RESPONSE_INVALID")
                    persist(conn, run, now)
                    return
                state.get("chapter_previews", {}).pop(chapter["id"], None)
                if chapter["content"]:
                    state["archive"].append(copy.deepcopy(chapter))
                write_content(
                    chapter, proposal["markdown"], None, "Review.GenerateChapter", stamp(now)
                )
                chapter.pop("review_source_id", None)
                if proposal.get("citation_format") == PAPER_PASSAGE:
                    chapter["citation_format"] = PAPER_PASSAGE
                else:
                    chapter.pop("citation_format", None)
                chapter.update(
                    knowledge_version_id=version, evidence=proposal["evidence"], citation_issues=[]
                )
                append_chapter_review(chapter, proposal, version, now)
                state.setdefault("chapter_dependencies", {})[chapter["id"]] = deps
            if row["operation"] in {"outline", "outline_review"}:
                outline = state["outline"]
                ids = proposal.get("outline_support_ids", [[] for _ in outline["chapters"]])
                allowed = set(proposal.get("evidence_context", {}).get("citation_ids", ()))
                if any(identity not in allowed for group in ids for identity in group):
                    raise ValueError("Outline support is outside the assessment evidence")
                state["outline_support"] = {
                    "revision": outline["revision"],
                    "version": version,
                    "chapters": {
                        entry["id"]: group
                        for entry, group in zip(outline["chapters"], ids, strict=True)
                    },
                }
            if row["operation"] in {"chapter", "chapter_review"}:
                record_chapter_omissions(conn, project["id"], chapter, proposal, version)
            if "evidence_context" in proposal:
                row["data"]["evidence_context"] = proposal["evidence_context"]
            update_task(conn, row, "succeeded", now)
            persist(conn, run, now)

    def finish_final(self, state, row, proposal, version, now, deps):
        task_data = row["data"]
        identity = task_data["final_id"]
        if row["operation"] == "finalize":
            sources = task_data["source_revisions"]
            chapters = [state["chapters"][c["chapter_id"]] for c in sources["chapters"]]
            body, refs, citation_issues = assemble_body(chapters)
            meta = proposal["metadata"]
            markdown = final_markdown(
                state["outline"]["title"], body, meta, proposal["bibliography"]
            )
            if markdown != proposal["reviewed_markdown"] or len(markdown) > 200000:
                raise ValueError("Final review must match the assembled manuscript")
            final = {
                "id": identity,
                "source_outline_title": state["outline"]["title"],
                "source_outline_confirmation": copy.deepcopy(state.get("confirmation")),
                "source_chapter_titles": {chapter["id"]: chapter["title"] for chapter in chapters},
                "source_outline_revision": sources["outline_revision"],
                "source_chapter_revisions": sources["chapters"],
                "knowledge_version_id": version,
                "references": refs,
                "citation_format": PAPER_PASSAGE,
                "acceptance": "accepted",
                "acceptance_source": "default",
                "review_history": [],
                "input_dependencies": deps,
                "original_bibliography": proposal["bibliography"],
                "abstract": meta["abstract"],
                "keywords": meta["keywords"],
            }
            write_content(final, markdown, None, "Review.Finalize", stamp(now))
            final.pop("confirmed_revision")
            final["citation_issues"] = review_issues(
                citation_issues, version, final["revision"], "citation_link"
            )
            state.setdefault("finals", {})[identity] = final
            state["current_final_id"] = identity
        elif row["operation"] == "final_components":
            final = state["finals"][identity]
            replacements = proposal["components"]
            if set(replacements) != set(task_data["components"]):
                raise ValueError("Final component selection changed")
            markdown = replace_final_components(final["content"]["content"], replacements)
            if len(markdown) > 200000:
                raise ValueError("Manuscript too long")
            state.setdefault("final_archive", []).append(copy.deepcopy(final))
            previous_state = final["content"]["content_state"]
            write_content(final, markdown, None, "Review.RegenerateFinalComponents", stamp(now))
            final.pop("confirmed_revision")
            final["content"]["content_state"] = previous_state
            final.pop("review_source_id", None)
            final.pop("abstract", None)
            final.pop("keywords", None)
            final["input_dependencies"] = deps
            final["original_bibliography"] = saved_bibliography(state, final)
            final["citation_issues"] = review_issues(
                final_citation_advice(
                    markdown,
                    final["references"],
                    final["original_bibliography"],
                    paper_passages=final.get("citation_format") == PAPER_PASSAGE,
                ),
                version,
                final["revision"],
                "citation_link",
            )
            final["issues"] = list(final["citation_issues"])
            return
        else:
            final = state["finals"][identity]
        append_chapter_review(final, proposal, version, now)
        final["issues"] = [*final["citation_issues"], *final["review_history"][-1]["issues"]]

    def fail(self, job, code):
        from rpb.adapters.review import persist, update_task

        with self.account.engine.begin() as conn:
            _, run, row = self._locked(conn, job)
            if row["status"] == "running":
                now = datetime.now(UTC)
                update_task(conn, row, "failed", now, code)
                persist(conn, run, now)
