"""Bounded synthesis, local proof checking and full-question audit."""

import re

from rpb.adapters.llm_provider import ProviderFailure
from rpb.adapters.research_agent_prompts import (
    AUDIT,
    MIX,
    ORIENTED_EXAMPLE,
    PLAN,
    REPORTED,
    REVISE,
    WRITE,
    WRITE_EXCERPTS,
    computation_guidance,
    scientific_checks,
)
from rpb.adapters.research_delivery import deliver
from rpb.adapters.research_provider import SENTENCE_BREAK, visible_answer
from rpb.adapters.research_scientific_review import resolve_anchor
from rpb.modules.research.domain.agent import (
    PERCENT,
    Memory,
    count_checks,
    decode,
    difference,
    exact,
    mix_weights,
    plain,
    require,
    weighted_miss,
)
from rpb.modules.research.domain.peer import (
    LABELS,
    PROSE,
    IntegrityError,
    adjudicate,
    calculate,
)


def _writing_packet(packet, visible):
    """Offer exact, local sentence choices without dropping context from either review."""
    if sum(len(row["excerpt"]) for row in packet) > 6000:
        return packet, {}
    choices = {}
    rows = []
    for row in packet:
        span = row["span"]
        item = visible[span]
        parts = [part.strip() for part in SENTENCE_BREAK.split(row["excerpt"]) if part.strip()]
        if (
            item.get("citation_structure") == "table"
            or not 2 <= len(parts) <= 48
            or len(set(parts)) != len(parts)
        ):
            rows.append(row)
            continue
        data = row.copy()
        del data["excerpt"]
        data["sentences"] = {str(i): text for i, text in enumerate(parts, 1)}
        choices[span] = data["sentences"]
        rows.append(data)
    return rows, choices


def _expand_sentences(claims, choices):
    """Resolve only offered handles. Normal quote and operand checks still apply."""
    require(type(claims) is list and 1 <= len(claims) <= 8)
    for claim in claims:
        require(type(claim) is dict and type(claim.get("sources")) is list)
        for source in claim["sources"]:
            require(type(source) is dict)
            if "sentence" not in source:
                continue
            if claim.get("kind") == "calculation":
                exact(source, "span", "sentence", "value")
            elif claim.get("kind") == "abs_diff_pp":
                exact(source, "span", "sentence", "metric", "group")
            else:
                exact(source, "span", "sentence")
            number = source.pop("sentence")
            options = choices.get(plain(source["span"]), {})
            require(type(number) is int and str(number) in options)
            source["quote"] = options[str(number)]
        if claim.get("kind") in PROSE:
            sources = claim["sources"]
            require(len(sources) <= 12)
            claim["sources"] = [x for i, x in enumerate(sources) if x not in sources[:i]]


def _sources(claim, visible):
    sources = claim["sources"]
    require(type(sources) is list and 1 <= len(sources) <= 12)
    refs = []
    quotes = []
    for source in sources:
        if claim["kind"] not in ("abs_diff_pp", "calculation"):
            exact(source, "span", "quote")
        span = plain(source["span"])
        require(span in visible)
        item = visible[span]
        quote = source["quote"]
        require(isinstance(quote, str) and quote.strip() and "«" not in quote and "»" not in quote)
        bounds = resolve_anchor(item, quote)
        require(bounds is not None)
        start, end = bounds
        original = item["excerpt"][start:end]
        require(original == quote)
        if claim["kind"] == "calculation" and {"span": span, "excerpt": original} in quotes:
            continue
        refs.append(f"[{item['evidence']['id']}] «{original}»")
        quotes.append({"span": span, "excerpt": original})
    require(len(set(refs)) == len(refs))
    return refs, quotes


def _identity(claim, question):
    # Changing the attribution label does not correct an unsupported statement.
    # Validated two-group assignments have only two possible permutations.
    # Compare the bound question order, never the spelling of a substring.
    mapping = None
    if claim["kind"] == "calculation":
        mapping = (claim["operator"], tuple((s["span"], s["value"]) for s in claim["sources"]))
    if claim["kind"] == "weighted_miss":
        first, second = claim["groups"]
        mapping = question.index(first["question"]) < question.index(second["question"])
    return (
        mapping,
        claim.get("text", claim["kind"]),
        frozenset((s["span"], s["quote"]) for s in claim["sources"]),
    )


def _duplicates_proof(claim, protected):
    """Never let redundant revision prose override a retained, recomputed point gap."""
    if claim.get("kind") not in PROSE:
        return False
    if not any(
        old["kind"] == "weighted_miss"
        and claim.get("qid") == old["qid"]
        and claim["sources"] == old["sources"]
        for old in protected
    ):
        return False
    if claim in protected:
        return False
    exact(claim, "qid", "kind", "text", "sources")
    text = plain(claim["text"], 1200)
    require(not any(c in text for c in "[]«»"))
    return bool(re.search(r"百分点|percentage[ -]points?", text, re.I))


def _checked_counts(rows, value):
    """Give reviewers the arithmetic trace without exposing internal evidence handles."""
    fields = (
        "group",
        "question_group",
        "successes",
        "trials",
        "misses",
        "weight_percent",
    )
    return {
        "groups": [{k: row[k] for k in fields} for row in rows],
        "pooled_misses": sum(row["misses"] for row in rows),
        "pooled_trials": sum(row["trials"] for row in rows),
        "absolute_gap_pp": value,
    }


def _worked_steps(question, claims):
    """Advice for the one allowed revision, never a basis for rejecting a revised draft."""
    text = " ".join(c.get("text", "") for c in claims)
    if not text or any(c["kind"] == "gap" for c in claims):
        return []
    if re.search(
        r"估算.{0,12}误差预算|estimate.{0,24}error budget", question, re.I
    ) and not re.search(r"√|平方和|开方|合成|合并|quadrature|sqrt|combined", text, re.I):
        return [
            "Add the numerical combined error budget with substitution if independence "
            "is supported, otherwise explain why it cannot be combined."
        ]
    if re.search(ORIENTED_EXAMPLE, question, re.I) and not re.search(
        r"[=＝]|[A-Za-zα-ω)]\s*[+−＋-]\s*[A-Za-zα-ω(]", text
    ):
        return [
            "Work through one explicitly labelled oriented example symbolically. "
            "Cite the rule as premise, and show the signed terms and their sum as inference."
        ]
    return []


def unsupported_agreement(
    claim: dict[str, object],
    quotes: list[dict[str, str]],
    operands: set[tuple[str, str]],
) -> bool:
    """A pair of reported values alone cannot establish agreement or its absence."""
    if not operands or "text" not in claim:
        return False
    # A shorter quotation (including a dropped full stop) is not new support.
    for item in quotes:
        excerpt = item["excerpt"].strip().rstrip(".。").rstrip()
        if not any(item["span"] == span and excerpt in quote for span, quote in operands):
            return False
    return bool(
        re.search(
            r"一致|相容|吻合|显著|矛盾|冲突|相符|"
            r"\b(?:dis)?agree(?:s|d|ment)?\b|\b(?:in)?consisten[ct]|"
            r"\b(?:in)?compatib|\bsignifican|\bconflict",
            str(claim["text"]),
            re.I,
        )
    )


def _target(issue, claims):
    match = re.fullmatch(r"c([1-8]):\s*(\S.*)", issue)
    if not match or re.search(r"[cq]\d+|global\b", match[2], re.I):
        return None
    index = int(match[1]) - 1
    return index if index < len(claims) else None


def _narrow(claims, findings):
    """Withhold only specifically challenged inferences, never facts or other controls."""
    removed = set()
    for issue in findings:
        index = _target(issue, claims)
        if index is None or claims[index]["kind"] not in LABELS:
            return None
        removed.add(index)
    keep = [c for i, c in enumerate(claims) if i not in removed]
    if not removed or not any(c["kind"] != "gap" for c in keep):
        return None
    blocked = {claims[i]["text"].strip().casefold() for i in removed}
    if any(c.get("text", "").strip().casefold() in blocked for c in keep):
        return None
    # One explicit limitation per affected question, including partly answered ones.
    affected = sorted({claims[i]["qid"] for i in removed})
    for qid in affected:
        if not any(c["qid"] == qid and c["kind"] == "gap" for c in keep):
            keep.append(dict(qid=qid, kind="gap", text="unverified", sources=[]))
    return keep, affected


class ResearchAgent:
    def __init__(self, provider, strategy, config, model, secret, history, question):
        self.provider = provider
        self.strategy = strategy
        self.inputs = (config, model, secret, history)
        self.memory = Memory(question)
        self.proofs = []
        self.advisory = False
        self.constraint = "strict"  # Tasks accepted before level selection.
        self.delivery_summary = {}

    def call(self, system, stage, task, sources, authorize, record):
        return self.provider._complete(
            *self.inputs, task, sources, authorize, record, system, stage
        )

    def packet(self, evidence):
        visible = self.memory.observe(evidence)
        packet = [
            {
                "span": span,
                "excerpt": item["excerpt"],
                "source_kind": item.get("source_kind"),
                "graph_paths": item.get("graph_paths", []),
            }
            for span, item in visible.items()
        ]
        task = {
            "original_question": self.memory.question,
            **self.memory.context(visible),
        }
        return visible, task, packet

    def plan(self, evidence, authorize, record):
        visible, task, packet = self.packet(evidence)
        try:
            raw = self.call(PLAN, "agent_plan", task, packet, authorize, record)
            query = self.memory.decide(raw, visible)
        except (ValueError, RecursionError, ProviderFailure) as exc:
            if not self.advisory or (
                isinstance(exc, ProviderFailure) and exc.code != "PROVIDER_RESPONSE_INVALID"
            ):
                raise
            self.memory.stop = "stop"
            if not self.memory.questions:
                self.memory.questions = [dict(id="q1", need=self.memory.question, gap="")]
            return None
        require(not query or not self.inputs[2] or self.inputs[2] not in query)
        return query

    def render(self, claims, visible, *, missing_sources=None, withheld=(), qualified=()):
        require(type(claims) is list and 1 <= len(claims) <= 8)
        required = {q["id"] for q in self.memory.questions} or {"q1"}
        answered = set()
        gaps = set()
        lines = []
        groups = []
        proofs = []
        missing = set(self.memory.missing(visible))
        # A request to repair point-gap prose must also release any dependent
        # unverified rate in the draft, including numerical repetitions in other subanswers.
        needs_mix_repair = (
            missing_sources is not None
            and bool(mix_weights(self.memory.question))
            and not any(isinstance(c, dict) and c.get("kind") == "weighted_miss" for c in claims)
            and any(
                isinstance(c, dict)
                and re.search(r"百分点|percentage[ -]points?", str(c.get("text", "")), re.I)
                for c in claims
            )
        )
        for index, claim in enumerate(claims, 1):
            require(type(claim) is dict)
            kind = claim.get("kind")
            if kind == "calculation":
                exact(claim, "qid", "kind", "operator", "sources")
            elif kind == "weighted_miss":
                exact(claim, "qid", "kind", "sources", "groups")
            elif kind == "abs_diff_pp":
                exact(claim, "qid", "kind", "sources")
            else:
                exact(claim, "qid", "kind", "text", "sources")
                text = plain(claim["text"], 1200)
                require(not any(c in text for c in "[]«»"))
            qid = plain(claim["qid"])
            require(qid in required)
            answered.add(qid)
            if kind == "gap":
                require(claim["sources"] == [])
                gaps.add(qid)
                reason = (
                    "必要的反例或限定条件未能纳入最终证据"
                    if qid in missing
                    else "本轮摘录不足以回答"
                )
                if qid in withheld and qid not in missing:
                    reason = "部分推论尚未通过核验，仅列出已核实的内容"
                label = ""
                need = (
                    self.memory.questions[int(qid[1:]) - 1]["need"] if self.memory.questions else ""
                )
                for phrase in (text, need):
                    if (
                        phrase
                        and len(phrase) <= 256
                        and phrase in self.memory.question
                        and not any(c in phrase for c in "[]«»“”")
                    ):
                        label = f"关于“{phrase}”，"
                        break
                if not label and len(required) > 1:
                    label = f"第{qid[1:]}项，"
                lines.append(f"{label}{reason}。")
                continue
            require(qid not in missing)
            require(kind in PROSE or kind in ("calculation", "abs_diff_pp", "weighted_miss"))
            if kind in PROSE and claim["sources"] == [] and missing_sources is not None:
                missing_sources.append(
                    f"{qid}: Supply evidence for this unsupported point or "
                    f"correct it using cited premises: {text}"
                )
                continue
            refs, quotes = _sources(claim, visible)
            if kind == "calculation":
                text, proof = calculate(claim, visible, self.memory.question, SENTENCE_BREAK)
                proofs.append(dict(proof, qid=qid, claim_id=f"c{index}"))
                text = "条件计算：" + text
            elif kind == "weighted_miss":
                require(len(quotes) == 1)
                src = claim["sources"][0]
                item = visible[src["span"]]
                text, value, pairs = weighted_miss(
                    self.memory.question, src["quote"], claim["groups"]
                )
                start = item["evidence"]["locator"]["start_offset"] + item["excerpt"].index(
                    src["quote"]
                )
                proofs.append(
                    dict(
                        qid=qid,
                        claim_id=f"c{index}",
                        operator=kind,
                        scope="hypothetical_mix",
                        value=value,
                        operands=[
                            dict(
                                evidence_id=item["evidence"]["id"],
                                **binding,
                                range=[start + a, start + b],
                            )
                            for (a, b), binding in pairs
                        ],
                    )
                )
            elif kind == "abs_diff_pp":
                value, anchors = difference(claim["sources"])
                text = f"两个报告值相差 {value} 个百分点，单凭差值无法判断统计相容性。"
                proofs.append(
                    {
                        "qid": qid,
                        "claim_id": f"c{index}",
                        "operator": kind,
                        "scope": "reported_values",
                        "value": value,
                        "operands": [
                            {
                                "metric": src["metric"],
                                "group": src["group"],
                                "evidence_id": visible[src["span"]]["evidence"]["id"],
                                "range": [
                                    visible[src["span"]]["evidence"]["locator"]["start_offset"]
                                    + visible[src["span"]]["excerpt"].index(src["quote"])
                                    + n
                                    for n in bounds
                                ],
                            }
                            for src, bounds in zip(claim["sources"], anchors, strict=True)
                        ],
                    }
                )
            else:
                if re.search(r"百分点|percentage[ -]points?", text, re.I):
                    quoted = any(
                        text == sentence.strip() and text == q["excerpt"].strip()
                        for q in quotes
                        for sentence in SENTENCE_BREAK.split(visible[q["span"]]["excerpt"])
                    )
                    if (
                        not quoted
                        and missing_sources is not None
                        and mix_weights(self.memory.question)
                    ):
                        missing_sources.append(
                            f"{qid}: Replace derived point-gap prose with weighted_miss "
                            "using the original success counts and paired group labels."
                        )
                        continue
                    if (
                        not quoted
                        and missing_sources is not None
                        and any(
                            re.search(
                                r"百分点|percentage[ -]points?",
                                visible[q["span"]]["excerpt"],
                                re.I,
                            )
                            for q in quotes
                        )
                    ):
                        missing_sources.append(
                            f"{qid}: Separate uncertainty units from differences. For an error "
                            "or a threshold use a dimensionless fraction with explicit conversion "
                            "and cited inputs as interpretation. A comparison of two reported "
                            "percentages still requires abs_diff_pp. Do not submit point-gap prose."
                        )
                        continue
                    require(quoted)
                if needs_mix_repair and missing_sources is not None:
                    inputs = set(PERCENT.findall(self.memory.question))
                    for q in quotes:
                        inputs.update(PERCENT.findall(q["excerpt"]))
                    if set(PERCENT.findall(text)) - inputs:
                        missing_sources.append(
                            f"{qid}: Do not retain unverified percentages. Give cited original "
                            "counts or qualitative reasoning for this part, using weighted_miss "
                            "once for the comparison. Avoid repeating its result elsewhere."
                        )
                        continue
                if kind in LABELS:
                    caution = "存在不同解释，待验证。" if (qid, text) in qualified else ""
                    text = LABELS[kind] + "：" + caution + text
            lines.append(text + " " + " ".join(refs))
            groups.append((claim, quotes))
        require(required == answered and set(self.memory.missing(visible)) <= gaps)
        return "\n".join(lines), groups, proofs

    def generate(
        self,
        config,
        model,
        secret,
        history,
        query,
        evidence,
        authorize,
        publish,
        *,
        record_capacity,
    ):
        visible, task, packet = self.packet(evidence)

        if self.advisory:
            return deliver(
                self, task, packet, visible, evidence, authorize, publish, record_capacity
            )

        # Search hypotheses and tentative gaps are not findings. Keep the question
        # identities, evidence roles and hard constraints for synthesis and review.
        task = {
            "original_question": task["original_question"],
            "questions": [{"id": q["id"], "need": q["need"]} for q in task["questions"]],
            "links": [{k: link[k] for k in ("qid", "span", "role")} for link in task["links"]],
            "unavailable_constraints": task["unavailable_constraints"],
        }

        checks = scientific_checks(query)
        fractions = count_checks(query, packet)
        if fractions:
            task["count_checks"] = fractions
            checks += (
                " count_checks means count/total and its complement (total-count)/total. "
                "Check the event and group in each ORIGINAL sentence. Never exchange success "
                "and miss percentages. Arithmetic aids are not evidence. Cite the passage."
            )

        qualified = set()

        def audit(payload, items, local=None):
            if local is not None:
                payload["line_id"] = f"c{local + 1}"
            payload["review_contract"] = "peer-v1"
            rules = checks
            if fractions and payload.get("scope") == "claim":
                # Local reviewers must not borrow uncited operands.
                payload["count_checks"] = count_checks(query, items)
            if payload.get("scope") == "claim" and len({row["span"] for row in items}) > 1:
                rules += (
                    " Evaluate the cited passages JOINTLY. For data lineage X reuses Y and "
                    "Y reuses Z, the two statements together support indirect dependence of X "
                    "on Z. Check identities and exact reuse scope. Do not require X itself to "
                    "mention Z or infer identical samples, total dependence or causation."
                )
            if payload.get("checked_counts"):
                rules += (
                    " checked_counts contains controller-verified integer arithmetic. "
                    "Check the input anchors, success event, applicability, group translation "
                    "and weights. Do not substitute model estimates for verified sums. "
                    "If correct, return an EMPTY issues array, never a confirmation string."
                )
            result = decode(
                self.call(
                    AUDIT + rules,
                    "agent_review",
                    payload,
                    items,
                    authorize,
                    record_capacity,
                )
            )
            exact(result, "issues")
            require(type(result["issues"]) is list and len(result["issues"]) <= 16)
            try:
                blocking, conditional = adjudicate(result["issues"], claims, local)
            except IntegrityError:
                raise ProviderFailure("PROVIDER_RESPONSE_INVALID") from None
            for index in conditional:
                c = claims[index]
                qualified.add((c["qid"], c["text"]))
            return blocking

        writing, choices = _writing_packet(packet, visible)
        initial_prompt = WRITE if choices else WRITE_EXCERPTS
        operators = REPORTED if sum(len(PERCENT.findall(i["excerpt"])) for i in packet) >= 2 else ""
        if len(mix_weights(query)) == 2:
            operators += MIX
            if fractions:
                task["calculation_contract"] = (
                    "Use weighted_miss once for the question asking for a percentage-point "
                    "comparison. This automatically answers both rates and their difference. "
                    "For a separate rate question give the corresponding original counts only. "
                    "For a probability interpretation use words only. Never restate the computed "
                    "difference or infer an unobserved population probability."
                )
        operators += computation_guidance(query)
        if checks:
            task["scientific_checks"] = checks
        request = task
        rejected = None
        protected = []
        disputed = set()
        reviewed_claims = 0
        withheld = ()
        for attempt in range(2):
            raw = self.call(
                (REVISE if attempt else initial_prompt) + operators + checks,
                "agent_synthesis" if not attempt else "agent_revision",
                request,
                writing,
                authorize,
                record_capacity,
            )
            result = decode(raw)
            defense = False
            discussion = {}
            if attempt and isinstance(result, dict) and "reply" in result:
                discussion = {
                    "objections": request["issues"],
                    "reply": plain(result.pop("reply"), 500),
                }
            if attempt and isinstance(result, dict) and "additions" in result:
                exact(result, "additions")
                changes = result["additions"]
                defense = changes == [] and bool(discussion) and request["allow_defense"]
                if not defense:
                    _expand_sentences(changes, choices)
                require(
                    all(c not in protected and c not in changes[:i] for i, c in enumerate(changes))
                )
                claims = [*protected, *changes]
            else:
                exact(result, "claims")
                claims = result["claims"]
                _expand_sentences(claims, choices)
                require(all(c in claims for c in protected))
            if attempt:
                require(len(claims) <= 8)
                claims = [c for c in claims if not _duplicates_proof(c, protected)]
            missing_sources = []
            draft, groups, proofs = self.render(
                claims, visible, missing_sources=None if attempt else missing_sources
            )
            issues = list(missing_sources)
            if not attempt and len(claims) < 8:
                issues.extend(_worked_steps(query, claims))
            operands = {
                (item["span"], item["excerpt"])
                for claim, quotes in groups
                if claim["kind"] == "abs_diff_pp"
                for item in quotes
            }
            checked = {
                proof["claim_id"]: _checked_counts(proof["operands"], proof["value"])
                for proof in proofs
                if proof["operator"] == "weighted_miss"
            }
            local_targets = []
            can_narrow = True
            reviewed_claims += len(groups)
            for claim, quotes in groups:
                index = next(i for i, c in enumerate(claims) if c is claim)
                payload = {"scope": "claim", "original_question": query, "claim": claim}
                if claim["kind"] == "weighted_miss":
                    payload["checked_counts"] = checked[f"c{claims.index(claim) + 1}"]
                if claim["kind"] == "calculation":
                    payload["verified_calculation"] = next(
                        p for p in proofs if p["claim_id"] == f"c{index + 1}"
                    )
                findings = audit(payload, quotes, index)
                if attempt and findings:
                    # The locally audited object has a controller-bound position.
                    # Do not derive a line number from reviewer-supplied prose.
                    position = index + 1
                    if any(
                        re.search(r"[cq]\d+|global\b", f, re.I) and _target(f, claims) != index
                        for f in findings
                    ):
                        can_narrow = False
                    local_targets.append(f"c{position}: local veto")
                if unsupported_agreement(claim, quotes, operands):
                    can_narrow = False
                    findings.append(
                        f"{claim['qid']}: Remove the separate agreement or significance verdict. "
                        "Give only the individual reported percentages and abs_diff_pp. "
                        "The controller already states the limits of the difference."
                    )
                identity = _identity(claim, self.memory.question)
                if not attempt:
                    if findings:
                        disputed.add(identity)
                    else:
                        protected.append(claim)
                elif identity in disputed:
                    can_narrow = False
                    findings.append("Unchanged disputed claim.")
                issues.extend(
                    f"{claim['qid']} — {claim.get('text', claim['kind'])[:120]}: {f}"
                    for f in findings
                )
            local_errors = bool(issues)
            # A controller veto or repeated disputed claim cannot be repaired by pruning.
            if not missing_sources:
                findings = audit(
                    {
                        **task,
                        "scope": "answer",
                        "draft": draft,
                        **({"program_proofs": proofs} if proofs else {}),
                        **({"discussion": discussion} if discussion else {}),
                        **({"checked_counts": checked} if checked else {}),
                        "line_ids": [f"c{i}" for i in range(1, len(claims) + 1)],
                    },
                    packet,
                )
                issues.extend(findings)
                if not attempt:
                    for i, c in enumerate(claims, 1):
                        if (
                            c in protected
                            and c["kind"] in LABELS
                            and any(f.startswith(f"c{i}:") for f in findings)
                        ):
                            protected.remove(c)
                            disputed.add(_identity(c, self.memory.question))
                            issues.append(f"{c['qid']}: Replace disputed inference: {c['text']}")
                # Reserve two planning calls, two drafts and two regular full audits.
                # Spend at most one unused claim slot on a fresh review, never a retry loop.
                if attempt and can_narrow and issues and reviewed_claims < 16:
                    narrowed = _narrow(claims, [*local_targets, *findings])
                    if narrowed:
                        claims, withheld = narrowed
                        draft, _, proofs = self.render(claims, visible, withheld=withheld)
                        issues = audit(
                            {
                                **task,
                                "scope": "answer",
                                "draft": draft,
                                "narrowed": withheld,
                                **({"program_proofs": proofs} if proofs else {}),
                                "line_ids": [f"c{i}" for i in range(1, len(claims) + 1)],
                            },
                            packet,
                        )
            if not issues and (draft != rejected or defense):
                if qualified:
                    draft, _, proofs = self.render(
                        claims, visible, qualified=qualified, withheld=withheld
                    )
                self.memory.withheld = tuple(withheld)
                self.memory.conclude(claims)
                self.proofs = proofs
                answer = visible_answer(draft, evidence)
                publish(answer)
                return answer
            rejected = None if missing_sources else draft
            request = {
                **task,
                "issues": issues,
                "allow_defense": bool(issues)
                and not local_errors
                and len(protected) == len(claims)
                and all(_target(issue, claims) is not None for issue in issues),
                "contested": [
                    {"qid": c["qid"], "text": c.get("text", c["kind"])}
                    for c in claims
                    if c not in protected
                ],
                "preserve_exactly": protected,
                "remaining_claims": 8 - len(protected),
            }
        raise ProviderFailure("PROVIDER_RESPONSE_INVALID")
