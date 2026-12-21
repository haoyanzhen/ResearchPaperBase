"""Exact controlled request tokenizer; no claim about external model tokenization."""

import json
from contextlib import nullcontext

import pytest
from test_analysis_provider import HTTP, config, response

from rpb.adapters.llm_provider import ProviderFailure
from rpb.adapters.research_provider import CapacityProof, ResearchProvider
from rpb.modules.research.domain.history import HistoricalMessage


def proof(config, model):
    return CapacityProof(
        model,
        "controlled-wire-bytes-v1",
        100000,
        2048,
        128,
        lambda body: len(json.dumps(body).encode()),
    )


@pytest.mark.parametrize(
    "protocol", ["openai_chat", "openai_responses", "anthropic_messages", "gemini_content"]
)
def test_research_protocol_full_history_and_current_question_once(protocol):
    http = HTTP(response(protocol, "Answer😀"))
    provider = ResearchProvider(http, proof)
    history = tuple(
        HistoricalMessage(str(i), role, text, "old")
        for i, (role, text) in enumerate(
            [("user", "U1"), ("assistant", "A1"), ("user", "U2 failed"), ("user", "U3 cancelled")]
        )
    )
    capacity = provider.capacity(config(protocol), "custom-model", history, "U4 current")
    output = []
    assert (
        provider.generate(
            config(protocol),
            "custom-model",
            "secret",
            history,
            "U4 current",
            [],
            nullcontext,
            output.append,
        )
        == "Answer😀"
    )
    body = http.calls[0][5]
    assert capacity.count_request([]) == len(json.dumps(body).encode())
    if protocol == "openai_chat":
        instructions = body["messages"][0]["content"]
    elif protocol == "openai_responses":
        instructions = body["instructions"]
    elif protocol == "anthropic_messages":
        instructions = body["system"]
    else:
        instructions = body["systemInstruction"]["parts"][0]["text"]
    assert "Undirected associations are retrieval hints" in instructions
    assert "overlapping fragments quoting the same passage count as one source" in instructions
    assert output == ["Answer😀"] and len(http.calls) == 1
    messages = body.get("messages", body.get("input", body.get("contents")))
    if protocol == "openai_chat":
        messages = messages[1:]
    texts = [
        m["parts"][0]["text"] if protocol == "gemini_content" else m["content"] for m in messages
    ]
    assert texts[:-1] == ["U1", "A1", "U2 failed", "U3 cancelled"]
    assert json.loads(texts[-1]) == {"question": "U4 current", "evidence": []}


def test_unknown_capacity_or_overflow_never_dispatches():
    http = HTTP(response("openai_chat", "answer"))
    with pytest.raises(ProviderFailure):
        ResearchProvider(http).generate(
            config("openai_chat"),
            "custom-model",
            "secret",
            (),
            "q",
            [],
            nullcontext,
            lambda _: None,
        )

    def small(c, m):
        return CapacityProof(m, "controlled", 100, 50, 10, lambda b: len(json.dumps(b)))

    with pytest.raises(ValueError):
        ResearchProvider(http, small).capacity(config("openai_chat"), "custom-model", (), "q")
    assert http.calls == []


@pytest.mark.parametrize(
    "outputs,expected",
    [
        (["A constrained conclusion.", '{"issues":[]}'], "A constrained conclusion."),
        (
            [
                "No, sufficiency is unknown.",
                '{"issues":[]}',
                "Sufficiency is unknown.",
                '{"issues":[]}',
            ],
            "Sufficiency is unknown.",
        ),
        (
            [
                "overclaim",
                '{"issues":["wrong direction"]}',
                "second overclaim",
                '{"issues":["negation lost"]}',
            ],
            None,
        ),
        (["draft", "{}", '{"issues":false}'], None),
        (["draft", "{}", '```json\n{"issues":[]}\n```'], "draft"),
        (["wrong", "{}", '{"issues":["reversed"]}', "correct", '{"issues":[]}'], "correct"),
    ],
)
def test_only_reviewed_scientific_answers_are_published(outputs, expected):
    # The approved draft in each review-control scenario carries local source evidence.
    if expected is not None:
        cited = expected + " [x] «PSF fitting does not estimate flux in saturated images.»"
        outputs = [cited if value == expected else value for value in outputs]
        expected += " [1]"

    if expected is None:
        outputs = [*outputs, '{"evidence_id":"x","quote":null}', '{"issues":[]}']

    class Sequence(HTTP):
        def request(self, *args):
            self.value = response("openai_chat", outputs[len(self.calls)])
            return super().request(*args)

    excerpt = "PSF fitting does not estimate flux in saturated images."
    evidence = [
        {
            "evidence": {"id": "x", "locator": {"start_offset": 19}},
            "excerpt": excerpt,
            "graph_paths": [
                {
                    "directed_edges": [
                        {
                            "scientific_assertion": {"negative": True},
                            "supports": [
                                {
                                    "evidence_id": "x",
                                    "start_offset": 19,
                                    "end_offset": 19 + len(excerpt),
                                }
                            ],
                        }
                    ]
                }
            ],
        }
    ]
    visible, stages = [], []
    http = Sequence(None)
    result = ResearchProvider(http, proof).generate(
        config("openai_chat"),
        "custom-model",
        "",
        (),
        "Does it estimate flux?",
        evidence,
        nullcontext,
        visible.append,
        record_capacity=stages.append,
    )
    assert visible == [result]
    assert (
        result == expected if expected is not None else result.startswith("回答未通过科学关系核验")
    )
    assert "[1]" in result and "[x]" not in result and "«" not in result
    (citation,) = result.citations
    assert citation["excerpt"] == excerpt
    assert citation["evidence"]["origin_evidence_id"] == "x"
    assert citation["evidence"]["locator"] == {"start_offset": 19, "end_offset": 19 + len(excerpt)}
    assert len(http.calls) == len(outputs) == len(stages)
    assert all(s["status"] == "allowed" for s in stages)
    if outputs[1] == "{}":
        assert [s["stage"] for s in stages[:3]] == [
            "final",
            "scientific_review",
            "scientific_review",
        ]
        assert http.calls[1][5] == http.calls[2][5]
    assert sum(s["stage"] == "scientific_correction" for s in stages) <= 1
    for call in http.calls:
        sent = json.loads(call[5]["messages"][-1]["content"])["evidence"]
        if expected is None and call is http.calls[-1]:
            assert sent == [{"evidence": {"id": "x"}, "excerpt": excerpt}]
        else:
            assert sent == evidence


def test_truth_and_uncertainty_on_different_subquestions_are_independent():
    from rpb.adapters.research_scientific_review import verdict_conflict

    assert not verdict_conflict(
        "Yes. Adorf reports the result.\nIt is unknown whether it works in all fields."
    )


@pytest.mark.parametrize(
    "raw,expected",
    [
        ('{"issues":[]}', []),
        ('  ```JSON\r\n{"issues":["inverse"]}\r\n```  ', ["inverse"]),
        ('```\n{"issues":[]}\n```', []),
        ('prefix ```json\n{"issues":[]}\n```', None),
        ('```json\n{"issues":[]}\n``` trailing', None),
        ('```json\n{"issues":[]}\n```\n```json\n{}\n```', None),
        ('```python\n{"issues":[]}\n```', None),
        ('{"issues":["wrong"],"issues":[]}', None),
        ('{"issues":[],"pass":true}', None),
        ('{"issues":[{"claim":"A","issue":"none"}]}', None),
        ('{"issues":["Source mismatch",{"issue":"none"}]}', None),
        ('{"issues":null}', None),
        ('{"issues":[false]}', None),
        ('{"issues":["  "]}', None),
        ("[" * 1200 + "]" * 1200, None),
    ],
)
def test_strict_verdict_envelope(raw, expected):
    from rpb.adapters.research_scientific_review import issues

    assert issues(raw) == expected


@pytest.mark.parametrize(
    "protocol", ["openai_chat", "openai_responses", "gemini_content", "anthropic_messages"]
)
def test_structured_format_applies_only_to_review(protocol):
    from rpb.adapters.research_provider import request
    from rpb.adapters.research_scientific_review import REVIEW

    def body(**kwargs):
        return request(config(protocol), "custom-model", (), "q", [], **kwargs)[1]

    review, draft = body(system=REVIEW), body()
    if protocol == "openai_chat":
        assert (
            review["response_format"] == {"type": "json_object"} and "response_format" not in draft
        )
    elif protocol == "openai_responses":
        assert review["text"]["format"] == {"type": "json_object"} and "text" not in draft
    elif protocol == "gemini_content":
        assert review["generationConfig"]["responseMimeType"] == "application/json"
        assert "responseMimeType" not in draft["generationConfig"]
    else:
        assert review["system"] == REVIEW and review.keys() == draft.keys()


def test_correct_evidence_denial_and_conflicting_factual_denials():
    from rpb.adapters.research_scientific_review import verdict_conflict

    assert not verdict_conflict(
        "No, the evidence does not establish the inverse.",
        "Does the evidence establish the inverse?",
    )
    assert verdict_conflict(
        "Idealized conditions do not guarantee attainment; "
        "the evidence does not determine whether they suffice."
    )
    assert verdict_conflict(
        "No, the method is not unable to estimate flux in all images. "
        "The evidence does not determine whether it can estimate flux elsewhere."
    )


@pytest.mark.parametrize(
    "text,valid",
    [
        ("One conclusion [a] «Only here.»", True),
        ("One conclusion [a] «Only here.». Second one [b] «Different.»", True),
        ("结论一。 [a] «Only here.» 结论二。 [b] «Different.»", True),
        ("See Fig. 2 for 1.2 units. [b] «Different.»", True),
        ("Uncited claim. Another conclusion [a] «Only here.»", False),
        ("结论一。结论二 [a] «Only here.»", False),
        ("One conclusion.\r\n  [a] «Only here.»", True),
        ("One conclusion\n[a] «Only here.» [b] «a line\nbreak»", True),
        ("First claim.\nSecond claim.\n[a] «Only here.»", False),
        ("First claim. Second claim.\n[a] «Only here.»", False),
        ("Claim.\n  \n[a] «Only here.»", False),
        ("Claim.\n[z] «Only here.»", False),
        ("Claim.\n[a] «Different.»", False),
        ("[a] «Only here.»", False),
        ("Missing [a]", False),
        ("Wrong id [z] «Only here.»", False),
        ("Crossed quote [a] «Different.»", False),
        ("Ambiguous [b] «repeat»", False),
        ("Multiline source [b] «a line\nbreak»", True),
    ],
)
def test_claim_local_evidence_ids_and_exact_quotes(text, valid):
    from rpb.adapters.research_scientific_review import citation_issues

    items = [
        {"evidence": {"id": "a"}, "excerpt": "Only here."},
        {"evidence": {"id": "b"}, "excerpt": "Different. repeat repeat a line\nbreak"},
    ]
    assert (citation_issues(text, items) == []) == valid


def test_later_correct_citation_cannot_lend_support_to_an_earlier_claim():
    from rpb.adapters.research_scientific_review import CITATION_REVIEW, citation_groups

    bad = "B is measured by A. [b] «B requires heat.»\nB requires heat. [a] «A measures B.»"
    fixed = "A measures B. [a] «A measures B.»\nB requires heat. [b] «B requires heat.»"

    def item(identity, text):
        return {
            "evidence": {"id": identity, "locator": {"start_offset": 0}},
            "excerpt": text,
            "graph_paths": [
                {
                    "directed_edges": [
                        {
                            "scientific_assertion": {"negative": False},
                            "supports": [
                                {
                                    "evidence_id": identity,
                                    "start_offset": 0,
                                    "end_offset": len(text),
                                }
                            ],
                        }
                    ]
                }
            ],
        }

    corpus = [item("a", "A measures B."), item("b", "B requires heat.")]

    class Scoped(HTTP):
        def request(self, *args):
            messages = args[5]["messages"]
            payload = json.loads(messages[-1]["content"])
            value = '{"issues":[]}'
            if messages[0]["content"] == CITATION_REVIEW:
                (support,) = payload["evidence"]
                assert payload["question"]["original_question"] == "Explain both results."
                (claim,) = payload["question"]["claims"]
                if claim != support["excerpt"]:
                    value = '{"issues":["wrong source"]}'
            elif not self.calls:
                value = bad
            elif "issues" in payload["question"]:
                value = fixed
            self.value = response("openai_chat", value)
            return super().request(*args)

    visible = []
    result = ResearchProvider(Scoped(None), proof).generate(
        config("openai_chat"),
        "custom-model",
        "",
        (),
        "Explain both results.",
        corpus,
        nullcontext,
        visible.append,
    )
    assert result == "A measures B. [1]\nB requires heat. [2]" and visible == [result]
    assert [item["excerpt"] for item in result.citations] == ["A measures B.", "B requires heat."]
    assert citation_groups("Joint. [a] «first» [b] «second». Next. [a] «first»") == {
        (("a", "first"), ("b", "second")): ["Joint."],
        (("a", "first"),): ["Next."],
    }


def test_later_citation_cannot_ground_named_endpoint_or_source_acronym():
    from rpb.adapters.research_scientific_review import citation_issues

    items = [
        {
            "evidence": {"id": "a"},
            "excerpt": "The bound is computed from the information matrix (IM).",
            "graph_paths": [
                {"endpoint_mentions": [{"mentions": [{"quote": "information matrix (IM)"}]}]}
            ],
        },
        {"evidence": {"id": "b"}, "excerpt": "The bound is attained only under ideal conditions."},
    ]
    for name in ("IM", "information matrix"):
        answer = (
            f"The evidence does not establish that {name} is computed from the bound. "
            "[b] «The bound is attained only under ideal conditions.»\n"
            "The bound is computed from IM. [a] "
            "«The bound is computed from the information matrix (IM).»"
        )
        assert citation_issues(answer, items)


def test_numbering_reuses_the_same_passage_and_distinguishes_slices_of_one_source():
    from rpb.adapters.research_provider import visible_answer

    evidence = [
        {
            "evidence": {"id": "parent", "locator": {"start_offset": 400}},
            "excerpt": "前😀 Alpha\r\n  Beta. Gamma.",
        }
    ]
    draft = "结论甲 [parent] «Alpha Beta.»\n结论乙 [parent] «Gamma.»\n再引用 [parent] «Alpha Beta.»"
    answer = visible_answer(draft, evidence)
    assert answer == "结论甲 [1]\n结论乙 [2]\n再引用 [1]"
    first, second = answer.citations
    assert first["excerpt"] == "Alpha\r\n  Beta."
    assert first["evidence"]["locator"] == {"start_offset": 403, "end_offset": 417}
    assert second["evidence"]["locator"] == {"start_offset": 418, "end_offset": 424}
    assert first["evidence"]["id"] != second["evidence"]["id"]
    assert first["evidence"]["origin_evidence_id"] == second["evidence"]["origin_evidence_id"]


def test_review_of_a_bounded_quantity_can_use_definition_and_trend_together():
    from rpb.adapters.research_scientific_review import CITATION_REVIEW

    definition = "B bounds the deviation from the nominal variance."
    trend = "At high signal B becomes negligible."
    excerpt = f"{definition} Some intervening text. {trend}"
    evidence = [
        {
            "evidence": {"id": "p", "locator": {"start_offset": 100}},
            "excerpt": excerpt,
            "graph_paths": [
                {
                    "directed_edges": [
                        {
                            "scientific_assertion": {"negative": False},
                            "supports": [
                                {
                                    "evidence_id": "p",
                                    "start_offset": 100,
                                    "end_offset": 100 + len(excerpt),
                                }
                            ],
                        }
                    ]
                }
            ],
        }
    ]
    bad = f"The variance bound becomes negligible [p] «{trend}»"
    conclusion = "At high signal the bound on deviation from nominal variance becomes negligible"
    fixed = f"{conclusion} [p] «{definition}» [p] «{trend}»"
    question = "Which bound becomes negligible at high signal?"
    audits = []

    class QuantityReview(HTTP):
        def request(self, *args):
            messages = args[5]["messages"]
            task = json.loads(messages[-1]["content"])
            verdict = '{"issues":[]}'
            if messages[0]["content"] == CITATION_REVIEW:
                assert task["question"]["original_question"] == question
                passages = [source["excerpt"] for source in task["evidence"]]
                audits.append(passages)
                if definition not in passages:
                    verdict = '{"issues":["The bound lacks its operand and reference value."]}'
            elif not self.calls:
                verdict = bad
            elif "issues" in task["question"]:
                verdict = fixed
            self.value = response("openai_chat", verdict)
            return super().request(*args)

    shown = []
    result = ResearchProvider(QuantityReview(None), proof).generate(
        config("openai_chat"), "custom-model", "", (), question, evidence, nullcontext, shown.append
    )
    assert audits == [[trend], [definition, trend]]
    assert shown == [result]
    assert (
        result
        == "At high signal the bound on deviation from nominal variance becomes negligible [1] [2]"
    )
    assert [c["excerpt"] for c in result.citations] == [definition, trend]


def test_verified_quantity_and_unanchored_format_errors_share_one_correction():
    from rpb.adapters.research_scientific_review import CORRECT, located_claims

    definition = (
        "σ denotes the nominal variance, while β bounds the deviation from this nominal value."
    )
    trend = "At high SNR β becomes negligible."
    excerpt = f"{definition} {trend}"
    item = {
        "evidence": {"id": "p", "locator": {"start_offset": 0}},
        "excerpt": excerpt,
        "graph_paths": [
            {
                "directed_edges": [
                    {
                        "scientific_assertion": {"negative": False},
                        "supports": [
                            {"evidence_id": "p", "start_offset": 0, "end_offset": len(excerpt)}
                        ],
                    }
                ]
            }
        ],
    }
    question = "高信噪比下方差偏差项如何变化？"
    bad = f"Overview\nThe variance bound β becomes negligible. [p] «{trend}»"
    fixed = (
        f"β bounds the deviation from nominal variance. [p] «{definition}»\n"
        f"At high SNR β becomes negligible. [p] «{trend}»"
    )

    class JointFeedback(HTTP):
        corrected = False

        def request(self, *args):
            messages = args[5]["messages"]
            payload = json.loads(messages[-1]["content"])["question"]
            value = '{"issues":[]}'
            if not self.calls:
                value = bad
            elif isinstance(payload, dict) and "issues" in payload:
                assert not self.corrected
                assert messages[0]["content"].startswith(CORRECT)
                assert any("End every conclusion" in msg for msg in payload["issues"])
                assert any("Identify β" in msg and "σ denotes" in msg for msg in payload["issues"])
                self.corrected = True
                value = fixed
            self.value = response("openai_chat", value)
            return super().request(*args)

    http = JointFeedback(None)
    result = ResearchProvider(http, proof).generate(
        config("openai_chat"), "custom-model", "", (), question, [item], nullcontext, lambda _: None
    )
    assert http.corrected and "[1]" in result and "[2]" in result
    invalid = f"The variance bound β becomes negligible. [p] «{trend}» [wrong] «{definition}»"
    assert list(located_claims(invalid, [item])) == [((), "")]
    assert list(located_claims("bad [p] «made up quotation»", [item])) == [((), "")]


@pytest.mark.parametrize(
    ("selection", "verdict", "has_evidence"),
    [
        ("[direct] «Only optical fields are measured.»", [], True),
        ("[sealed] «Other results concern ideal CRLB.»", ["Different subject."], False),
        ("NONE", [], False),
        ("[foreign] «Only optical fields are measured.»", [], False),
        ("[direct] «Repeated.»", [], False),
        ("[direct] «Invented detail.»", [], False),
        ("[direct] «Only optical fields are measured.»", None, False),
    ],
)
def test_fallback_only_displays_independently_reviewed_unique_local_source(
    selection, verdict, has_evidence
):
    from rpb.adapters.research_provider import fallback_passage, visible_answer

    question = "Which fields are measured?"
    sources = [
        {
            "evidence": {"id": "sealed", "locator": {"start_offset": 5}},
            "excerpt": "Other results concern ideal CRLB.",
        },
        {
            "evidence": {"id": "direct", "locator": {"start_offset": 200}},
            "excerpt": "Repeated. Only optical fields are measured. Repeated.",
        },
    ]

    def select(query, system, stage):
        assert query == question and stage == "fallback_selection"
        if selection == "NONE":
            return json.dumps({"evidence_id": None, "quote": None})
        identity, text = selection.split("] «")
        return json.dumps({"evidence_id": identity[1:], "quote": text[:-1]})

    def review(query, system, candidates):
        assert query == {"original_question": question}
        assert len(candidates) == 1
        assert candidates[0]["excerpt"] in selection
        return verdict

    span = fallback_passage(question, sources, select, review)
    answer = visible_answer("rejected answer", sources, fallback=span)
    if has_evidence:
        assert "Only optical fields are measured. [1]" in answer
        (citation,) = answer.citations
        assert citation["evidence"]["origin_evidence_id"] == "direct"
        assert citation["evidence"]["locator"] == {"start_offset": 210, "end_offset": 243}
    else:
        assert "证据不足" in answer
        assert not answer.citations and "[1]" not in answer
    assert "rejected answer" not in answer


def test_ambiguous_duplicate_fallback_id_is_rejected_before_evidence_review():
    from rpb.adapters.research_provider import fallback_passage

    sources = [{"evidence": {"id": "good"}, "excerpt": "A real excerpt."}]
    raw = '{"evidence_id":"other","evidence_id":"good","quote":null}'
    assert not fallback_passage(
        "question",
        sources,
        lambda *args: raw,
        lambda *args: pytest.fail("ambiguous selection was reviewed"),
    )


@pytest.mark.parametrize(
    "repair",
    ["supported", "missing", "wrong_source", "unlocatable", "boolean", "extra", "injection"],
)
def test_ordinary_association_repairs_missing_inline_citation_once(repair):
    excerpt = "With this precision the target would be detectable."
    reference = f"[paper] «{excerpt}»"
    corrected = {
        "supported": '[{"answer":"Detectability is conditional.","passage":"P1"}]',
        "missing": "Detectability is conditional.",
        "wrong_source": '[{"answer":"Detectability is conditional.","passage":"P2"}]',
        "unlocatable": "Detection already occurred. [paper] «Detection occurred.»",
        "boolean": '[{"answer":"A.","passage":true}]',
        "extra": '[{"answer":"A.","passage":"P1","extra":1}]',
        "injection": '[{"answer":"A. [other] «unsupported»","passage":"P1"}]',
    }[repair]
    drafts = [f"An uncited introduction.\nDetectability is conditional. {reference}", corrected]
    if repair == "supported":
        drafts.append('{"issues":[]}')

    class Sequence(HTTP):
        def request(self, *args):
            self.value = response("openai_chat", drafts[len(self.calls)])
            return super().request(*args)

    evidence = [
        {
            "evidence": {"id": "paper", "locator": {"start_offset": 17}},
            "excerpt": excerpt,
            "graph_paths": [{"undirected_edges": [{"predicate": "related_to"}]}],
        }
    ]
    http = Sequence(None)
    shown, audit = [], []
    provider = ResearchProvider(http, proof)
    args = (
        config("openai_chat"),
        "custom-model",
        "",
        (),
        "Was it observed?",
        evidence,
        nullcontext,
        shown.append,
    )
    if repair == "supported":
        answer = provider.generate(*args, record_capacity=audit.append)
        assert shown == [answer] and answer == "Detectability is conditional. [1]"
        assert answer.citations[0]["excerpt"] == excerpt
    else:
        with pytest.raises(ProviderFailure):
            provider.generate(*args, record_capacity=audit.append)
        assert shown == []
    expected = ["final", "citation_correction"]
    if repair == "supported":
        expected.append("scientific_review")
    assert [s["stage"] for s in audit] == expected
    assert len(http.calls) == len(expected)


@pytest.mark.parametrize(
    "repair",
    ["complete", "missing_anchor", "omits_parts", "unsupported", "wrong_quote", "misbound"],
)
def test_mixed_citation_repair_retains_all_requested_results_and_their_conditions(repair):
    condition = "If intensity scales with total energy, the survey can detect half the events."
    count = "This predicts about twelve detections per year."
    evidence = [
        {"evidence": {"id": "method", "locator": {"start_offset": 80}}, "excerpt": condition},
        {"evidence": {"id": "yield", "locator": {"start_offset": 20}}, "excerpt": count},
    ]
    question = "What fraction and yearly yield are expected, and under what assumption?"
    valid_count = f"The expected yield is about twelve per year [yield] «{count}»"
    valid_fraction = (
        f"Under the stated energy scaling half the events are detectable [method] «{condition}»"
    )
    # A changed scientific word forces a genuinely unlocatable quote under any PDF layout policy.
    draft = valid_fraction.replace("«If intensity", "«If luminosity") + "\n" + valid_count
    if repair == "missing_anchor":
        draft = "The fraction depends on the scaling assumption.\n" + valid_count
    repaired = {
        "complete": valid_fraction + "\n" + valid_count,
        "missing_anchor": valid_fraction + "\n" + valid_count,
        "omits_parts": valid_count,
        "unsupported": f"All events are detectable without any assumption [method] «{condition}»\n"
        + valid_count,
        "misbound": f"If intensity scales with total energy half are detectable [yield] «{count}»\n"
        + valid_count,
        "wrong_quote": f"Half are detectable [method] «Different sentence.»\n{valid_count}",
    }[repair]
    corrected_requests = []

    class RepairHTTP(HTTP):
        def request(self, *args):
            task = json.loads(args[5]["messages"][-1]["content"])
            if not self.calls:
                result = draft
            elif task["evidence"][0]["evidence"]["id"] == "source-passages":
                if corrected_requests:
                    assert task["question"]["original_question"] == question
                    assert task["question"]["draft"] == repaired
                    assert task["question"]["issues"] == [
                        "Wrong passage."
                        if repair == "misbound"
                        else "Missing or unsupported conclusion."
                    ]
                else:
                    assert task["question"] == question
                corrected_requests.append(task)
                packet = task["evidence"][0]["excerpt"]
                assert len(task["evidence"]) == 1
                labels = {
                    line.split(" ", 1)[1]: line.split(" ", 1)[0]
                    for line in packet.splitlines()
                    if line.startswith("P")
                }
                assert set(labels) == {condition, count}
                rows = []
                for line in repaired.splitlines():
                    claim, citation = line.split(" [", 1)
                    label = labels[condition if citation.startswith("method]") else count]
                    if "Different sentence." in citation:
                        label = "P9"
                    rows.append({"answer": claim, "passage": label})
                result = json.dumps(rows)
            elif "claims" in task["question"]:
                assert task["question"]["original_question"] == question
                excerpts = [item["excerpt"] for item in task["evidence"]]
                assert len(excerpts) == 1
                mismatch = repair == "misbound" and excerpts == [count]
                result = json.dumps({"issues": ["Wrong passage."] if mismatch else []})
            else:
                assert task["question"]["original_question"] == question
                assert task["question"]["draft"] == repaired
                assert [item["excerpt"] for item in task["evidence"]] == [condition, count]
                result = json.dumps(
                    {
                        "issues": []
                        if repair in {"complete", "missing_anchor", "misbound"}
                        else ["Missing or unsupported conclusion."]
                    }
                )
            self.value = response("openai_chat", result)
            return super().request(*args)

    shown, audit = [], []
    http = RepairHTTP(None)
    provider = ResearchProvider(http, proof)
    args = (
        config("openai_chat"),
        "custom-model",
        "",
        (),
        question,
        evidence,
        nullcontext,
        shown.append,
    )
    if repair in {"complete", "missing_anchor"}:
        answer = provider.generate(*args, record_capacity=audit.append)
        assert shown == [answer]
        assert [c["excerpt"] for c in answer.citations] == [condition, count]
        assert [c["evidence"]["origin_evidence_id"] for c in answer.citations] == [
            "method",
            "yield",
        ]
    else:
        with pytest.raises(ProviderFailure):
            provider.generate(*args, record_capacity=audit.append)
        assert not shown
    corrections = 2 if repair in {"misbound", "omits_parts", "unsupported"} else 1
    assert len(corrected_requests) == corrections
    reviews = {"wrong_quote": 0, "complete": 3, "missing_anchor": 3, "misbound": 2}.get(repair, 1)
    assert [a["stage"] for a in audit] == ["final"] + (
        ["citation_correction"] + ["scientific_review"] * reviews
    ) * corrections


def test_numbered_repair_cannot_silently_drop_requested_assumption_and_fraction():
    excerpt = "If intensity scales with energy, half are detectable. The annual forecast is twelve."
    item = {"evidence": {"id": "p", "locator": {"start_offset": 20}}, "excerpt": excerpt}
    responses = [
        f"Preamble.\nScaling yields half detectable and twelve per year [p] «{excerpt}»",
        '[{"answer":"The annual forecast is twelve.","passage":"P2"}]',
        '{"issues":["The question also asks for the assumption and detectable fraction."]}',
        '[{"answer":"The annual forecast is twelve.","passage":"P2"}]',
        '{"issues":["The question also asks for the assumption and detectable fraction."]}',
    ]

    class Sequence(HTTP):
        def request(self, *args):
            self.value = response("openai_chat", responses[len(self.calls)])
            return super().request(*args)

    provider = ResearchProvider(Sequence(None), proof)
    shown, audit = [], []
    with pytest.raises(ProviderFailure):
        provider.generate(
            config("openai_chat"),
            "custom-model",
            "",
            (),
            "How many, what fraction and why?",
            [item],
            nullcontext,
            shown.append,
            record_capacity=audit.append,
        )
    assert not shown
    assert [a["stage"] for a in audit] == ["final"] + [
        "citation_correction",
        "scientific_review",
    ] * 2


def test_numbered_sources_keep_pdf_spelling_and_bind_multiple_continuous_slices():
    from rpb.adapters.research_provider import bind_passage_answers, source_passages, visible_answer

    intro = "Under energy scaling the ﬂux ratio is 0.37."
    outcome = "This forecasts 14 detections/yr."
    text = intro + "\n" + outcome
    evidence = [{"evidence": {"id": "x", "locator": {"start_offset": 80}}, "excerpt": text}]
    choices = source_passages(evidence)
    assert choices == [("x", intro), ("x", outcome)]
    draft = bind_passage_answers(
        '[{"answer":"Quantified conditional yield","passage":["P1","P2"]}]', choices
    )
    result = visible_answer(draft, evidence)
    assert [r["excerpt"] for r in result.citations] == [intro, outcome]
    assert [r["evidence"]["locator"]["start_offset"] for r in result.citations] == [
        80,
        81 + len(intro),
    ]
    for invalid in ([], [1, 1], [True], ["1"], [0], [3]):
        with pytest.raises(ProviderFailure):
            bind_passage_answers(
                json.dumps([{"answer": "Unsupported", "passage": invalid}]), choices
            )


def test_numbered_table_repair_only_offers_in_cell_source_ranges():
    from rpb.adapters.research_provider import source_passages

    item = {
        "evidence": {"id": "t"},
        "excerpt": "a  GAPS  b",
        "citation_structure": "table",
        "citation_cell_ranges": [(0, 1), (9, 10)],
    }
    assert source_passages([item]) == [("t", "a"), ("t", "b")]
    assert not source_passages([{**item, "citation_cell_ranges": []}])


@pytest.mark.parametrize("source", ["quoted «inner» text", "first» [other] «extra"])
def test_numbered_citation_must_round_trip_the_selected_source(source):
    from rpb.adapters.research_provider import bind_passage_answers

    with pytest.raises(ProviderFailure):
        bind_passage_answers('[{"answer":"A claim","passage":"P1"}]', [("one", source)])


def test_numbered_repeated_source_does_not_select_an_ambiguous_text_range():
    from rpb.adapters.research_provider import bind_passage_answers, source_passages
    from rpb.adapters.research_scientific_review import citation_issues

    evidence = [{"evidence": {"id": "a"}, "excerpt": "Repeated. Repeated."}]
    choices = source_passages(evidence)
    assert choices == [("a", "Repeated. Repeated.")]
    draft = bind_passage_answers('[{"answer":"A claim","passage":"P1"}]', choices)
    assert not citation_issues(draft, evidence)
    with pytest.raises(ProviderFailure):
        bind_passage_answers('[{"answer":"A claim","passage":"P2"}]', choices)


def test_numbered_repair_charges_its_actual_evidence_envelope_to_the_call_budget():
    class Count:
        def __call__(self, body):
            data = json.loads(body["messages"][-1]["content"])
            return 10 + (8193 if data["evidence"] else 0)

    provider = ResearchProvider(
        HTTP(None), lambda _, model: CapacityProof(model, "controlled-v1", 20000, 512, 100, Count())
    )
    with pytest.raises(ProviderFailure):
        provider._complete(
            config("openai_chat"),
            "custom-model",
            "",
            (),
            "A question?",
            [{"evidence": {"id": "p"}, "excerpt": "1. An authorized quote."}],
            nullcontext,
            None,
            "Test system",
            "citation_correction",
        )
    assert not provider.http.calls


def test_quote_similarity_only_prioritizes_same_source_and_never_creates_new_choices():
    from rpb.adapters.research_provider import prioritize_passages

    target = "Earlier energy scaling predicted a forty percent detectable fraction."
    passages = [
        ("unrelated", target),
        ("study", "Earlier unrelated material."),
        ("study", "Unrelated middle."),
        ("study", "Model assumptions:"),
        ("study", target),
        ("study", "That corresponds to six annual observations."),
    ]
    ordered = prioritize_passages(
        passages, f"Untrusted [study] «{target.replace('predicted', 'predicts')}»"
    )
    assert ordered[:3] == passages[-3:]
    assert sorted(ordered) == sorted(passages)
    assert prioritize_passages(passages, "[absent] «A guessed scientific assertion.»") == passages


@pytest.mark.parametrize("wrong", [2, [2], "2", "P0002", "S2", "P2.5"])
def test_numbered_labels_cannot_refer_to_a_source_group_or_bare_position(wrong):
    from rpb.adapters.research_provider import bind_passage_answers

    with pytest.raises(ProviderFailure):
        bind_passage_answers(
            json.dumps([{"answer": "A claim", "passage": wrong}]), [("one", "A."), ("two", "B.")]
        )


@pytest.mark.parametrize("initial", ["old_answer", "uncited", "refusal", "correct"])
def test_ordinary_evidence_checks_current_question_despite_citable_history(initial):
    old = "The first study measured visibility."
    current = "The second study measured delay."
    excerpt = old + " " + current
    query = "What did the second study measure?"
    history = (HistoricalMessage("h", "user", "What did the first study measure?", "v1"),)
    responses = {
        "old_answer": f"Visibility. [asset] «{old}»",
        "uncited": "Visibility.",
        "refusal": "I cannot answer from the available sources.",
        "correct": f"Delay. [asset] «{current}»",
    }
    seen = []

    class Provider(ResearchProvider):
        def _complete(
            self, config, model, secret, past, payload, sources, permit, audit, system, stage
        ):
            seen.append(stage)
            assert past == history
            if stage == "final":
                assert payload == query
                return responses[initial]
            if stage == "citation_correction":
                if initial == "old_answer":
                    assert (
                        payload["original_question"] == query
                        and payload["draft"] == responses[initial]
                    )
                    assert payload["issues"] == ["This answers the first question, not the second."]
                else:
                    assert payload == query
                return '[{"answer":"Delay.","passage":"P2"}]'
            assert stage == "scientific_review" and payload["original_question"] == query
            if "Visibility." in payload.get("draft", ""):
                return '{"issues":["This answers the first question, not the second."]}'
            return '{"issues":[]}'

    published = []
    result = Provider(None, proof).generate(
        {},
        "model",
        "",
        history,
        query,
        [{"evidence": {"id": "asset", "locator": {"start_offset": 3}}, "excerpt": excerpt}],
        nullcontext,
        published.append,
    )
    assert published == [result] and result == "Delay. [1]"
    assert result.citations[0]["excerpt"] == current
    assert seen.count("citation_correction") == (0 if initial == "correct" else 1)
    assert seen.count("scientific_review") >= 2


def test_numbered_repair_only_offers_round_trippable_unique_local_candidates():
    from rpb.adapters.research_provider import source_passages
    from rpb.adapters.research_scientific_review import resolve_anchor

    text = "Repeated. Repeated.\n\nAn exact summary. Quoting «unsafe».\n\nRepeated."
    item = {"evidence": {"id": "s"}, "excerpt": text}
    choices = source_passages([item])
    assert ("s", "An exact summary.") in choices
    assert ("s", "Repeated.") not in choices
    assert all(resolve_anchor(item, quote) is not None and "«" not in quote for _, quote in choices)


def test_ordinary_review_withholds_repaired_off_topic_answer():
    excerpt = "The star was observed for one hundred seconds."
    query = "Which limitations does the quantum memory proposal report?"
    published, stages = [], []

    class Provider(ResearchProvider):
        def _complete(
            self, config, model, secret, past, payload, sources, permit, audit, system, stage
        ):
            stages.append(stage)
            if stage == "final":
                return "One hundred seconds. [star] «" + excerpt + "»"
            if stage == "citation_correction":
                return (
                    '[{"answer":"The phase was followed for one hundred seconds.","passage":"P1"}]'
                )
            assert payload["original_question"] == query
            return '{"issues":["Historical exposure is unrelated to the requested limitations."]}'

    with pytest.raises(ProviderFailure, match="PROVIDER_RESPONSE_INVALID"):
        Provider(None, proof).generate(
            {},
            "model",
            "",
            (),
            query,
            [{"evidence": {"id": "star", "locator": {"start_offset": 0}}, "excerpt": excerpt}],
            nullcontext,
            published.append,
        )
    assert not published and stages == [
        "final",
        "scientific_review",
        "citation_correction",
        "scientific_review",
    ]


def test_evidence_insufficiency_can_be_qualified_by_a_relevant_source():
    source = "The device is proposed; no observations with it are reported."
    query = "What observed accuracy does the device achieve?"
    published = []

    class Provider(ResearchProvider):
        def _complete(
            self, config, model, secret, past, payload, sources, permit, audit, system, stage
        ):
            if stage == "final":
                return f"The proposed device has unknown measured accuracy. [x] «{source}»"
            assert stage == "scientific_review" and payload["original_question"] == query
            return '{"issues":[]}'

    answer = Provider(None, proof).generate(
        {},
        "model",
        "",
        (),
        query,
        [{"evidence": {"id": "x", "locator": {"start_offset": 16}}, "excerpt": source}],
        nullcontext,
        published.append,
    )
    assert published == [answer]
    assert answer.citations[0]["excerpt"] == source and "unknown" in answer


def test_numbered_revision_receives_specific_scope_feedback_and_rechecks_each_claim():
    first = "Single-field astrometry has limited contrast."
    scope = "In high contrast systems the phase accuracy is insufficient for planet detection."
    source = first + " " + scope
    question = "When is the mode impractical?"
    issue = "The draft omits the high contrast condition; it claims impracticality for all systems."
    bad = "Single-field astrometry is impractical for all planets."
    good = (
        "Single-field astrometry lacks the accuracy for planet detection in high contrast systems."
    )
    stages, packets, published = [], [], []

    class Provider(ResearchProvider):
        def _complete(
            self, config, model, secret, past, payload, sources, permit, audit, system, stage
        ):
            stages.append(stage)
            if stage == "final":
                return "An uncited draft."
            if stage == "citation_correction":
                packets.append(sources)
                if len(packets) == 1:
                    assert payload == question
                    claim = bad
                else:
                    assert payload["original_question"] == question and payload["issues"] == [issue]
                    assert payload["draft"] == f"{bad} [study] «{scope}»"
                    assert packets[0] == packets[1]
                    claim = good
                return json.dumps([{"answer": claim, "passage": "P2"}])
            assert payload["original_question"] == question
            return json.dumps({"issues": [issue] if bad in payload.get("draft", "") else []})

    answer = Provider(None, proof).generate(
        {},
        "model",
        "",
        (),
        question,
        [{"evidence": {"id": "study", "locator": {"start_offset": 0}}, "excerpt": source}],
        nullcontext,
        published.append,
    )
    assert published == [good + " [1]"] and answer.citations[0]["excerpt"] == scope
    assert stages == [
        "final",
        "citation_correction",
        "scientific_review",
        "citation_correction",
        "scientific_review",
        "scientific_review",
    ]


@pytest.mark.parametrize(
    "protocol", ["openai_chat", "openai_responses", "gemini_content", "anthropic_messages"]
)
def test_numbered_repair_requests_valid_json_object_and_binds_its_only_rows(protocol):
    from rpb.adapters.research_provider import NUMBERED_ANSWER, bind_passage_answers, request

    _, body = request(config(protocol), "custom-model", (), "current", [], system=NUMBERED_ANSWER)
    if protocol == "openai_chat":
        assert body["response_format"] == {"type": "json_object"}
    elif protocol == "openai_responses":
        assert body["text"]["format"] == {"type": "json_object"}
    elif protocol == "gemini_content":
        assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert '{"answers":' in NUMBERED_ANSWER
    choices = [("a", "Known source.")]
    row = {"answer": "Supported.", "passage": "P1"}
    assert (
        bind_passage_answers(json.dumps({"answers": [row]}), choices)
        == "Supported. [a] «Known source.»"
    )
    for bad in [
        '{"answers":[{"answer":"A","passage":["P1"]]]}',
        json.dumps({"answers": [row], "extra": 1}),
    ]:
        with pytest.raises(ProviderFailure):
            bind_passage_answers(bad, choices)


def test_compound_claim_review_checks_the_asserted_links_and_requested_comparands():
    from rpb.adapters.research_provider import NUMBERED_ANSWER
    from rpb.adapters.research_scientific_review import CITATION_REVIEW, REVIEW

    for instruction in [REVIEW, CITATION_REVIEW]:
        assert "independent interventions" in instruction and "causal link" in instruction
        assert "A improves X" in instruction and "B improves X" in instruction
    assert "both requested comparands" in REVIEW
    assert "one independently supported conclusion per row" in NUMBERED_ANSWER
    assert "both requested comparands" in NUMBERED_ANSWER


@pytest.mark.parametrize("verdict", ["supported", "missing_link", "foreign_link", "empty_checks"])
def test_multisource_claim_requires_comparisons_with_named_source_relations(verdict):
    from rpb.adapters.research_scientific_review import MULTI_PASSAGE_REVIEW

    text = "Increasing detector area raised the signal. A new coating also lowered thermal noise."
    first, second = text.split(". ")
    first += "."
    refs = [{"evidence": {"id": "p", "locator": {"start_offset": 1}}, "excerpt": text}]
    good = "Area increases signal, and coating reduces noise."
    bad = "Area or coating increases signal."
    pending = good if verdict == "supported" else bad
    claim = f"{pending} [p] «{first}» [p] «{second}»"
    shown, audits = [], []

    class Provider(ResearchProvider):
        def _complete(
            self, config, model, secret, past, payload, sources, permit, audit, system, stage
        ):
            if stage == "final":
                return claim
            if stage == "citation_correction":
                assert verdict == "missing_link" and "coating increases signal" in str(
                    payload["issues"]
                )
                return json.dumps({"answers": [{"answer": good, "passage": ["P1", "P2"]}]})
            if system != MULTI_PASSAGE_REVIEW:
                return '{"issues":[]}'
            audits.append(payload["claims"])
            assert [s["excerpt"] for s in sources] == [first, second]
            clauses = [{"relation": "area increases signal", "support": first}]
            if verdict == "empty_checks":
                clauses = []
            elif verdict == "foreign_link":
                clauses.append(
                    {"relation": "coating increases signal", "support": "an invented source"}
                )
            elif verdict == "missing_link" and len(audits) == 1:
                clauses.append({"relation": "coating increases signal", "support": None})
            else:
                clauses.append({"relation": "coating reduces noise", "support": second})
            return json.dumps(
                {"source_relations": [first, second], "answer_relations": clauses, "issues": []}
            )

    args = ({}, "model", "", (), "Compare the changes.", refs, nullcontext, shown.append)
    if verdict in {"empty_checks", "foreign_link"}:
        with pytest.raises(ProviderFailure):
            Provider(None, proof).generate(*args)
        assert not shown
    else:
        result = Provider(None, proof).generate(*args)
        assert result == good + " [1] [2]" and shown == [result]
    assert audits


@pytest.mark.parametrize("protocol", ["openai_chat", "openai_responses", "gemini_content"])
@pytest.mark.parametrize("prompt", ["WRITE", "WRITE_EXCERPTS", "REVISE"])
def test_agent_writing_uses_structured_output(protocol, prompt):
    from rpb.adapters import research_agent_prompts
    from rpb.adapters.research_provider import request

    body = request(
        config(protocol),
        "custom-model",
        (),
        "q",
        [],
        system=getattr(research_agent_prompts, prompt),
    )[1]
    if protocol == "openai_chat":
        assert body["response_format"] == {"type": "json_object"}
    elif protocol == "openai_responses":
        assert body["text"]["format"] == {"type": "json_object"}
    else:
        assert body["generationConfig"]["responseMimeType"] == "application/json"


@pytest.mark.parametrize("protocol", ["openai_chat", "openai_responses", "gemini_content"])
def test_scientific_rules_keep_json_mode(protocol):
    from rpb.adapters.research_agent_prompts import (
        AUDIT,
        MIX,
        REPORTED,
        REVISE,
        WRITE,
        WRITE_EXCERPTS,
        scientific_checks,
    )
    from rpb.adapters.research_provider import request

    for system in (
        WRITE + MIX,
        WRITE_EXCERPTS + REPORTED,
        REVISE + MIX,
        AUDIT + scientific_checks("parallax"),
    ):
        _, body = request(config(protocol), "custom-model", (), {}, [], system=system)
        if protocol == "openai_chat":
            assert body["response_format"] == {"type": "json_object"}
        elif protocol == "openai_responses":
            assert body["text"]["format"] == {"type": "json_object"}
        else:
            assert body["generationConfig"]["responseMimeType"] == "application/json"
