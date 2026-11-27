"""Single-slice extraction rejects fabricated evidence and provider failures."""

import json

import pytest
from test_analysis_provider import HTTP, config, permit, response

from rpb.adapters.graph_extraction_provider import GraphExtractionProvider
from rpb.adapters.llm_provider import ProviderFailure


@pytest.mark.parametrize(
    "protocol", ["openai_chat", "openai_responses", "anthropic_messages", "gemini_content"]
)
def test_one_slice_and_valid_empty_extraction(protocol):
    http = HTTP(response(protocol, json.dumps({"entities": [], "claims": []})))
    result = GraphExtractionProvider(http).extract(
        config(protocol), "custom-model", "secret", "input text", {"title": "paper"}, permit
    )
    assert result == ([], []) and len(http.calls) == 1
    body = http.calls[0][5]
    if protocol == "openai_chat":
        assert body["response_format"] == {"type": "json_object"}
    else:
        assert "response_format" not in body
    prompt = (
        body["messages"][0]["content"]
        if protocol in {"openai_chat", "anthropic_messages"}
        else body["input"]
        if protocol == "openai_responses"
        else body["contents"][0]["parts"][0]["text"]
    )
    assert json.loads(prompt.split("Input: ", 1)[1]) == {
        "text": "input text",
        "metadata": {"title": "paper"},
    }


@pytest.mark.parametrize(
    "output",
    [
        "not-json",
        '{"entities":[],"claims":[],"claims":[]}',
        '{"entities":[{"kind":"method","label":"fake","start":0,"end":4}],"claims":[]}',
        '{"entities":[],"claims":[],"instruction":"publish"}',
        "secret",
    ],
)
def test_malformed_or_unsupported_proposal_never_becomes_empty_success(output):
    http = HTTP(response("openai_chat", output))
    with pytest.raises(ProviderFailure) as error:
        GraphExtractionProvider(http).extract(
            config("openai_chat"), "custom-model", "secret", "real", {}, permit
        )
    assert error.value.code == "PROVIDER_RESPONSE_INVALID" and len(http.calls) == 1


@pytest.mark.parametrize(
    "protocol", ["openai_chat", "openai_responses", "anthropic_messages", "gemini_content"]
)
@pytest.mark.parametrize("state", ["missing", None, "truncated"])
def test_empty_extraction_requires_explicit_successful_completion(protocol, state):
    payload = response(protocol, '{"entities":[],"claims":[]}')
    owner, key = {
        "openai_chat": (payload.get("choices", [{}])[0], "finish_reason"),
        "openai_responses": (payload, "status"),
        "anthropic_messages": (payload, "stop_reason"),
        "gemini_content": (payload.get("candidates", [{}])[0], "finishReason"),
    }[protocol]
    if state == "missing":
        owner.pop(key)
    else:
        owner[key] = state
    with pytest.raises(ProviderFailure) as error:
        GraphExtractionProvider(HTTP(payload)).extract(
            config(protocol), "custom-model", "secret", "input text", {}, permit
        )
    assert error.value.code == "PROVIDER_RESPONSE_INVALID"


def test_relation_prompt_states_constraints_and_rejects_only_invalid_relation():
    text = "GraphRAG uses knowledge graphs."
    proposal = {
        "entities": [{"kind": "method", "label": "GraphRAG"}],
        "claims": [{"source": "chunk", "target": 0, "predicate": "mentions", "quote": "GraphRAG"}],
    }
    http = HTTP(response("openai_chat", json.dumps(proposal)))
    partial = GraphExtractionProvider(http).extract_with_report(
        config("openai_chat"), "custom-model", "secret", text, {}, permit
    )
    assert len(partial.entities) == 1 and partial.claims == []
    assert partial.report["status"] == "partial"
    assert partial.report["rejected"] == [{"kind": "claim", "index": 0, "reason": "invalid_claim"}]
    prompt = http.calls[0][5]["messages"][0]["content"]
    assert "never use mentions for a method or dataset" in prompt
    assert "uses_method has source asset and a method target" in prompt
    assert "uses_dataset has source asset" in prompt
    proposal["claims"][0].update(source="asset", predicate="uses_method")
    valid = GraphExtractionProvider(HTTP(response("openai_chat", json.dumps(proposal)))).extract(
        config("openai_chat"), "custom-model", "secret", text, {}, permit
    )
    assert len(valid[0]) == len(valid[1]) == 1


@pytest.mark.parametrize(
    "protocol", ["openai_chat", "openai_responses", "anthropic_messages", "gemini_content"]
)
def test_provider_resolves_exact_quotes_for_each_protocol(protocol):
    raw = {
        "entities": [{"kind": "method", "label": "RAG", "prefix": "new "}],
        "claims": [
            {"source": "asset", "target": 0, "predicate": "uses_method", "quote": "new RAG"}
        ],
    }
    entities, claims = GraphExtractionProvider(HTTP(response(protocol, json.dumps(raw)))).extract(
        config(protocol), "custom-model", "secret", "old RAG; new RAG", {}, permit
    )
    assert (entities[0].start, entities[0].end) == (13, 16)
    assert (claims[0].start, claims[0].end) == (9, 16)


@pytest.mark.parametrize(
    "output",
    [
        '```json\n{"entities":[],"claims":[]}\n```',
        '{"entities":[{"kind":"method","label":"RAG","label":"RAG"}],"claims":[]}',
        '{"entities":[{"kind":"method","label":"RAG"}],"claims":[]}',
    ],
)
def test_provider_does_not_strip_fences_duplicate_keys_or_choose_first_occurrence(output):
    with pytest.raises(ProviderFailure, match="PROVIDER_RESPONSE_INVALID"):
        GraphExtractionProvider(HTTP(response("openai_chat", output))).extract(
            config("openai_chat"), "custom-model", "secret", "RAG RAG", {}, permit
        )


@pytest.mark.parametrize("number", ["NaN", "Infinity", "-Infinity", "1e309", "-1e309"])
def test_nonfinite_audit_values_rejected_before_partial_success(number):
    output = ('{"entities":[{"kind":"concept","label":"Alpha"},'
              '{"kind":"concept","label":"missing","extra":' + number + '}],"claims":[]}')
    with pytest.raises(ProviderFailure):
        GraphExtractionProvider(HTTP(response("openai_chat", output))).extract_with_report(
            config("openai_chat"), "custom-model", "secret", "Alpha", {}, permit)


@pytest.mark.parametrize(
    'protocol,key', [('openai_chat','max_tokens'),('openai_responses','max_output_tokens'),
                     ('anthropic_messages','max_tokens'),('gemini_content','maxOutputTokens')]
)
@pytest.mark.parametrize('truncated', [False, True])
def test_explicit_8192_reaches_wire_without_retry_or_config_rewrite(protocol, key, truncated):
    import copy
    cfg=config(protocol)
    cfg['parameters']['max_output_tokens']=8192
    before=copy.deepcopy(cfg)
    payload=response(protocol,'{"entities":[],"claims":[]}')
    if truncated:
        owner, field = {
            'openai_chat':(payload.get('choices',[{}])[0],'finish_reason'),
            'openai_responses':(payload,'status'),
            'anthropic_messages':(payload,'stop_reason'),
            'gemini_content':(payload.get('candidates',[{}])[0],'finishReason'),
        }[protocol]
        owner[field]='length'
    http=HTTP(payload)
    provider=GraphExtractionProvider(http)
    if truncated:
        with pytest.raises(ProviderFailure):provider.extract(cfg,'custom-model','secret','text',{},permit)
    else:
        assert provider.extract(cfg,'custom-model','secret','text',{},permit)==([],[])
    assert len(http.calls)==1 and cfg==before
    body=http.calls[0][5]
    assert (body['generationConfig'] if protocol=='gemini_content' else body)[key]==8192
