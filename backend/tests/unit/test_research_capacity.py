"""Approved counting modes, complete B history, fail-closed external boundaries."""

import copy
from contextlib import contextmanager, nullcontext

import pytest
from test_analysis_provider import config, response

from rpb.adapters.llm_provider import ProviderFailure
from rpb.adapters.research_provider import ResearchProvider
from rpb.modules.research.domain.history import HistoricalMessage

ENDPOINTS = {
    "openai_responses": "https://api.openai.com/v1",
    "anthropic_messages": "https://api.anthropic.com/v1",
    "gemini_content": "https://generativelanguage.googleapis.com/v1beta",
}


class OfficialHTTP:
    def __init__(self, protocol, count=100, limit=10000):
        self.protocol, self.count, self.limit = protocol, count, limit
        self.calls = []

    def request(self, endpoint, path, secret, protocol, version, body, timeout, authorize):
        with authorize():
            self.calls.append((path, copy.deepcopy(body)))
        if body is None:
            return {
                "id": "model",
                "name": "models/model",
                "max_input_tokens": self.limit,
                "max_tokens": 4096,
                "inputTokenLimit": self.limit,
                "outputTokenLimit": 4096,
                "supportedGenerationMethods": ["generateContent", "countTokens"],
            }
        if path.endswith(("count_tokens", "countTokens", "input_tokens")):
            return {"input_tokens": self.count, "totalTokens": self.count}
        return response(protocol, "Answer")


def setup(protocol, **kwargs):
    c = config(protocol)
    c["base_url"] = ENDPOINTS[protocol]
    return (
        c,
        "gpt-6-astra" if protocol == "openai_responses" else "model",
        OfficialHTTP(protocol, **kwargs),
    )


@pytest.mark.parametrize("protocol", ENDPOINTS)
def test_official_count_preserves_complete_history_and_output_reserve(protocol):
    c, model, http = setup(protocol)
    history = tuple(
        HistoricalMessage(str(i), role, text, "v1")
        for i, (role, text) in enumerate(
            [("user", "U1"), ("assistant", "A1"), ("user", "failed U2"), ("user", "cancelled U3")]
        )
    )
    provider = ResearchProvider(http)
    capacity = provider.capacity(
        c, model, history, "U4", secret="test-secret", authorize=nullcontext
    )
    assert capacity.count_request([]) == (100 if protocol == "openai_responses" else 105)
    seen = []
    assert (
        provider.generate(c, model, "test-secret", history, "U4", [], nullcontext, seen.append)
        == "Answer"
    )
    assert seen == ["Answer"]
    sent = http.calls[-1][1]
    for path, counted in http.calls:
        if path.endswith(("count_tokens", "countTokens", "input_tokens")):
            body = counted.get("generateContentRequest", counted)
            key = (
                "input"
                if protocol == "openai_responses"
                else "contents"
                if protocol == "gemini_content"
                else "messages"
            )
            assert body[key] == sent[key]
            messages = body[key]
            texts = [m["parts"][0]["text"] if "parts" in m else m["content"] for m in messages]
            assert texts[:-1] == ["U1", "A1", "failed U2", "cancelled U3"]
            assert texts[-1].count("U4") == 1
    assert (
        sent.get(
            "max_output_tokens",
            sent.get("max_tokens", sent.get("generationConfig", {}).get("maxOutputTokens")),
        )
        == 2048
    )


@pytest.mark.parametrize("protocol", ENDPOINTS)
@pytest.mark.parametrize("value", [None, True, -1, 1.5, "100"])
def test_invalid_count_never_generates(protocol, value):
    c, model, http = setup(protocol, count=value)
    with pytest.raises(ProviderFailure):
        ResearchProvider(http).generate(
            c, model, "test-secret", (), "q", [], nullcontext, lambda _: None
        )
    assert not any(
        p.endswith(("/responses", "/messages", ":generateContent")) for p, _ in http.calls
    )


@pytest.mark.parametrize("protocol", ENDPOINTS)
def test_counting_itself_requires_live_authorization(protocol):
    c, model, http = setup(protocol)

    @contextmanager
    def denied():
        raise ProviderFailure("STATE_OPERATION_NOT_ALLOWED")
        yield

    with pytest.raises(ProviderFailure):
        ResearchProvider(http).capacity(
            c, model, (), "private", secret="test-secret", authorize=denied
        )
    assert http.calls == []


@pytest.mark.parametrize("protocol", ENDPOINTS)
def test_gateway_does_not_inherit_official_capability(protocol):
    c, model, http = setup(protocol)
    c["base_url"] = "https://gateway.invalid/v1"
    with pytest.raises(ProviderFailure):
        ResearchProvider(http).capacity(
            c, model, (), "q", secret="test-secret", authorize=nullcontext
        )
    assert http.calls == []


def test_estimate_rounds_up_and_reserves_margin_without_truncating():
    c, model, http = setup("anthropic_messages", count=101, limit=3180)
    provider = ResearchProvider(http)
    capacity = provider.capacity(c, model, (), "q", secret="test-secret", authorize=nullcontext)
    assert capacity.count_request([]) == 107
    assert capacity.remaining(8192) == (107, 1)
    http.count = 102
    with pytest.raises(ValueError):
        provider.generate(c, model, "test-secret", (), "q", [], nullcontext, lambda _: None)
    assert all(path != "/messages" for path, _ in http.calls)


def test_final_recount_failure_cannot_generate():
    c, model, http = setup("openai_responses")
    provider = ResearchProvider(http)
    provider.capacity(c, model, (), "q", secret="test-secret", authorize=nullcontext)
    http.count = 1050000
    with pytest.raises(ValueError):
        provider.generate(c, model, "test-secret", (), "q", [], nullcontext, lambda _: None)
    assert all(path != "/responses" for path, _ in http.calls)


def test_missing_output_setting_is_explicit_in_generation():
    c, model, http = setup("openai_responses")
    c["parameters"] = {}
    ResearchProvider(http).generate(
        c, model, "test-secret", (), "q", [], nullcontext, lambda _: None
    )
    assert http.calls[-1][1]["max_output_tokens"] == 4096


def test_output_above_model_cap_rejected_before_counting():
    c, model, http = setup("openai_responses")
    c["parameters"]["max_output_tokens"] = 128001
    with pytest.raises(ProviderFailure):
        ResearchProvider(http).capacity(
            c, model, (), "q", secret="test-secret", authorize=nullcontext
        )
    assert http.calls == []


def test_final_audit_uses_recount_not_preparation_and_retains_rejection():
    c, model, http = setup("anthropic_messages")
    provider = ResearchProvider(http)
    provider.capacity(c, model, (), "q", secret="test-secret", authorize=nullcontext)
    http.count, http.limit = 101, 12000
    audit = []
    provider.generate(
        c,
        model,
        "test-secret",
        (),
        "q",
        [],
        nullcontext,
        lambda _: None,
        record_capacity=audit.append,
    )
    assert audit[-1]["input_tokens"] == 107
    assert audit[-1]["context_limit"] == 12000
    assert audit[-1]["max_output_tokens"] == 4096
    assert audit[-1]["status"] == "allowed" and audit[-1]["stage"] == "final"
    http.count = None
    with pytest.raises(ProviderFailure):
        provider.generate(
            c,
            model,
            "test-secret",
            (),
            "q",
            [],
            nullcontext,
            lambda _: None,
            record_capacity=audit.append,
        )
    assert audit[-1]["status"] == "rejected"
    assert audit[-1]["context_limit"] == 12000
    assert audit[-1]["reason"] == "PROVIDER_RESPONSE_INVALID"
