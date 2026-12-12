import json
from contextlib import nullcontext

import pytest
from test_analysis_provider import HTTP, config, response
from test_research_provider import proof

from rpb.adapters.llm_provider import ProviderFailure
from rpb.adapters.research_provider import ResearchProvider
from rpb.adapters.research_worker import merge_rankings
from rpb.modules.knowledge.domain.retrieval import RankedChunk


@pytest.mark.parametrize(
    "protocol", ["openai_chat", "openai_responses", "anthropic_messages", "gemini_content"]
)
@pytest.mark.parametrize("query", [None, "dual field atmospheric turbulence"])
def test_one_authorized_decision(protocol, query):
    http = HTTP(response(protocol, json.dumps({"query": query})))
    audit, permits = [], []

    def permit():
        permits.append(True)
        return nullcontext()

    evidence = [{"excerpt": "first result"}]
    cfg = config(protocol)
    assert (
        ResearchProvider(http, proof).followup(
            cfg, "model", "", (), "双场模式", evidence, permit, audit.append
        )
        == query
    )
    assert permits == [True]
    (call,) = http.calls
    assert call[-1] == cfg["timeout_seconds"]
    wire = json.dumps(call[5], ensure_ascii=False)
    assert "first result" in wire and "双场模式" in wire
    assert audit[0]["stage"] == "followup" and audit[0]["status"] == "allowed"


@pytest.mark.parametrize(
    "raw",
    [
        "null",
        "{}",
        "[]",
        '{"query":false}',
        '{"query":""}',
        '{"query":["x"]}',
        '{"query":"x","query":null}',
        '{"query":"x","tool":"web"}',
        json.dumps({"query": "a" * 513}),
        json.dumps({"query": "a\nb"}),
        "bad",
    ],
)
def test_invalid_decision_never_retried(raw):
    http = HTTP(response("openai_chat", raw))
    with pytest.raises(ProviderFailure):
        ResearchProvider(http, proof).followup(
            config("openai_chat"), "model", "", (), "q", [], nullcontext, None
        )
    assert len(http.calls) == 1


def test_decision_cannot_exceed_evidence_cap():
    http = HTTP(None)
    audit = []
    with pytest.raises(ProviderFailure):
        ResearchProvider(http, proof).followup(
            config("openai_chat"),
            "model",
            "",
            (),
            "q",
            [{"excerpt": "a" * 8193}],
            nullcontext,
            audit.append,
        )
    assert not http.calls and audit[0]["status"] == "rejected"


def test_merge_retains_best_provenance_without_duplicate_votes():
    weak = RankedChunk("b", 0.01, ("vector",), ())
    strong = RankedChunk("b", 0.03, ("vector", "lexical"), ())
    other = RankedChunk("a", 0.03, ("vector", "lexical"), ())
    assert merge_rankings([weak, other], [strong]) == [other, strong]
    assert merge_rankings([strong, other], [weak]) == [other, strong]


def test_omitted_date_is_not_a_project_wide_negative():
    source = "The measurement of Vega was 3.3 mas."
    bad = "整个项目没有记载日期。"
    good = "所给摘录未列出日期。"
    published = []

    class Provider(ResearchProvider):
        def _complete(
            self,
            config,
            model,
            secret,
            history,
            query,
            evidence,
            authorize,
            record_capacity,
            system,
            stage,
        ):
            if stage == "final":
                assert "Limit absence claims" in system
                return f"{bad} [x] «{source}»"
            if stage == "citation_correction":
                assert "Limit absence claims" in system
                return json.dumps({"answers": [{"answer": good, "passage": "P1"}]})
            assert "excerpts omit it" in system
            return json.dumps({"issues": ["overclaim"] if bad in query["draft"] else []})

    result = Provider(None, proof).generate(
        {},
        "model",
        "",
        (),
        "观测日期？",
        [{"evidence": {"id": "x", "locator": {"start_offset": 0}}, "excerpt": source}],
        nullcontext,
        published.append,
    )
    assert published == [good + " [1]"] and result.citations[0]["excerpt"] == source


@pytest.mark.parametrize("verdict", ['{"issues":[]}', '{"issues":["source has date"]}'])
def test_no_relevant_excerpt_requires_review_and_clears_citations(verdict):
    published = []
    replies = iter(["Unverified draft", '{"insufficient": true}', verdict])

    class Provider(ResearchProvider):
        def _complete(self, *args):
            return next(replies)

    def generate():
        return Provider(None, proof).generate(
            {},
            "model",
            "",
            (),
            "观测日期？",
            [
                {
                    "evidence": {"id": "x", "locator": {"start_offset": 0}},
                    "excerpt": "Unrelated text.",
                }
            ],
            nullcontext,
            published.append,
        )

    if "source has date" in verdict:
        with pytest.raises(ProviderFailure):
            generate()
        assert not published
    else:
        result = generate()
        assert published == ["本轮检索到的摘录不足以回答该问题。"] and not result.citations
