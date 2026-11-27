"""Requirements for a bounded, location-only repair; all HTTP is controlled."""

import copy
import json
from contextlib import contextmanager

import pytest
from test_analysis_provider import config, permit, response

from rpb.adapters.graph_extraction_provider import GraphExtractionProvider
from rpb.adapters.llm_provider import ProviderFailure
from rpb.modules.knowledge.domain.graph_correction import replay_report

TEXT = "old Alpha; new Alpha"
FIRST = {
    "entities": [{"kind": "concept", "label": "Alpha"}],
    "claims": [{"source": "asset", "target": 0, "predicate": "mentions", "quote": "Alpha"}],
}
GOOD = copy.deepcopy(FIRST)
GOOD["entities"][0]["prefix"] = "new "
GOOD["claims"][0]["prefix"] = "new "


class SequenceHTTP:
    def __init__(self, protocol="openai_chat", values=None, audit=None):
        self.protocol, self.values = protocol, values or [FIRST, GOOD]
        self.calls, self.audit = [], audit

    def request(self, *args):
        with args[-1]():
            if self.calls and self.audit is not None:
                assert self.audit[-1]["correction"]["state"] == "dispatching"
                assert self.audit[-1]["first"]["proposal"] == FIRST
            self.calls.append(copy.deepcopy(args[:-1]))
        value = self.values[len(self.calls) - 1]
        if isinstance(value, Exception):
            raise value
        return response(self.protocol, json.dumps(value) if not isinstance(value, str) else value)


def extract(http, *, text=TEXT, metadata=None, authorize=permit, audit=None, cfg=None):
    return GraphExtractionProvider(http).extract_with_report(
        cfg or config(http.protocol),
        "custom-model",
        "secret",
        text,
        metadata or {},
        authorize,
        record_attempt=audit.append if audit is not None else None,
    )


@pytest.mark.parametrize(
    "protocol", ["openai_chat", "openai_responses", "anthropic_messages", "gemini_content"]
)
def test_once_success_same_protocol_full_input_and_audit(protocol):
    audit = []
    http = SequenceHTTP(protocol, audit=audit)
    cfg = config(protocol)
    cfg["parameters"]["max_output_tokens"] = 8192
    result = extract(http, audit=audit, cfg=cfg)
    assert len(http.calls) == 2
    assert result.entities[0].start == result.claims[0].start == 15
    assert result.report["status"] == "complete"
    assert [a["correction"]["state"] for a in audit] == ["pending", "dispatching", "completed"]
    assert result.report["attempts"][0]["proposal"] == FIRST
    assert result.report["attempts"][1]["proposal"] == GOOD
    assert replay_report(TEXT, result.report) == result
    for call in http.calls:
        assert TEXT in json.dumps(call[5])
        assert call[:5] == http.calls[0][:5]
        assert 8192 in (
            call[5].get("max_tokens"),
            call[5].get("max_output_tokens"),
            call[5].get("generationConfig", {}).get("maxOutputTokens"),
        )
    assert "Repair ONLY location fields" in json.dumps(http.calls[1][5])


@pytest.mark.parametrize(
    "second",
    [
        FIRST,
        {"entities": [], "claims": []},
        "not json",
        {"entities": [{**GOOD["entities"][0], "kind": "method"}], "claims": GOOD["claims"]},
        {"entities": GOOD["entities"], "claims": []},
        ProviderFailure("CONFIG_CONNECTION_FAILED"),
    ],
)
def test_second_failure_blocks_without_third_call_and_retains_first(second):
    audit = []
    http = SequenceHTTP(values=[FIRST, second], audit=audit)
    with pytest.raises(ProviderFailure):
        extract(http, audit=audit)
    assert len(http.calls) == 2 and audit[-1]["correction"]["state"] == "failed"
    assert audit[-1]["first"]["proposal"] == FIRST


@pytest.mark.parametrize(
    "first",
    [
        {"entities": [{**FIRST["entities"][0], "kind": "unknown"}], "claims": []},
        {"entities": [{**FIRST["entities"][0], "prefix": None}], "claims": []},
        {"entities": [{**FIRST["entities"][0], "label": "absent"}], "claims": []},
        {
            "entities": FIRST["entities"],
            "claims": [{**FIRST["claims"][0], "predicate": "uses_method"}],
        },
        {"entities": FIRST["entities"], "claims": [{**FIRST["claims"][0], "target": True}]},
        {"entities": FIRST["entities"], "claims": [{**FIRST["claims"][0], "extra": 1}]},
        {"entities": FIRST["entities"], "claims": [{**FIRST["claims"][0], "quote": "absent"}]},
        "not json",
    ],
)
def test_non_location_failures_never_trigger_correction(first):
    http = SequenceHTTP(values=[first])
    with pytest.raises(ProviderFailure):
        extract(http)
    assert len(http.calls) == 1


def test_partial_and_empty_success_do_not_retry():
    for proposal in (
        {"entities": [], "claims": []},
        {"entities": [*FIRST["entities"], {"kind": "concept", "label": "new"}], "claims": []},
    ):
        http = SequenceHTTP(values=[proposal])
        result = extract(http)
        assert result.report["status"] in {"complete", "partial"}
        assert len(http.calls) == 1


def test_corrected_partial_is_allowed_without_changing_original_core():
    fixed = copy.deepcopy(GOOD)
    fixed["claims"][0]["prefix"] = "old "
    http = SequenceHTTP(values=[FIRST, fixed])
    result = extract(http)
    assert len(result.entities) == 1 and not result.claims
    assert result.report["status"] == "partial"


@pytest.mark.parametrize("field", ["policy", "first", "second", "revision", "count"])
def test_sealed_audit_replay_rejects_tampering(field):
    report = copy.deepcopy(extract(SequenceHTTP()).report)
    if field == "policy":
        report["correction_policy"]["max_corrections"] = 2
    if field == "first":
        report["attempts"][0]["proposal"] = GOOD
    if field == "second":
        report["attempts"][1]["proposal"] = FIRST
    if field == "revision":
        report["validation_revision"] = "partial-items-v1"
    if field == "count":
        report["accepted_entities"] = 2
    with pytest.raises(ValueError):
        replay_report(TEXT, report)


def test_structured_correction_uses_trusted_scope_and_replays():
    good = copy.deepcopy(FIRST)
    for key in ("entities", "claims"):
        good[key][0]["structure_id"] = "new"
    result = extract(
        SequenceHTTP(values=[FIRST, good]), metadata={"structure_scopes": {"new": [11, 20]}}
    )
    assert result.entities[0].start == 15
    assert replay_report(TEXT, result.report, {"new": [11, 20]}) == result
    with pytest.raises(ValueError):
        replay_report(TEXT, result.report, {"new": [0, 3]})


def test_revocation_before_correction_dispatch_prevents_second_request():
    calls = 0

    @contextmanager
    def authorize():
        nonlocal calls
        calls += 1
        if calls == 2:
            raise PermissionError("revoked")
        yield

    http = SequenceHTTP()
    with pytest.raises(PermissionError):
        extract(http, authorize=authorize)
    assert len(http.calls) == 1


def test_correction_input_budget_checked_again_without_truncation(monkeypatch):
    import rpb.adapters.graph_extraction_provider as module

    limits = iter([100000, 1])
    monkeypatch.setattr(module, "context_window", lambda *args: next(limits))
    http = SequenceHTTP()
    with pytest.raises(ProviderFailure) as error:
        extract(http)
    assert error.value.code == "CONFIG_CONNECTION_FAILED" and len(http.calls) == 1


def test_archived_round8_failure_with_controlled_context_correction():
    from pathlib import Path

    fixture = Path(__file__).resolve().parents[1] / "fixtures" / "graph-correction-round8.json"
    record = json.loads(fixture.read_text())
    source, original = record["source"], record["original"]
    fixed = copy.deepcopy(original)
    # Deliberately supplied test answers; production never picks an occurrence.
    contexts = ['"explanation": "', '"explanation": "The ', '"explanation": "']
    for i, prefix in enumerate(contexts):
        fixed["entities"][i]["prefix"] = prefix
        fixed["claims"][i]["prefix"] = prefix
    http = SequenceHTTP(values=[original, fixed])
    result = extract(http, text=source["text"], metadata=source["metadata"])
    assert len(http.calls) == 2
    assert len(result.entities) == 3 and len(result.claims) == 3
    assert result.report["status"] == "partial"
    assert result.report["rejected"] == [{"kind": "claim", "index": 3, "reason": "invalid_claim"}]
    assert replay_report(source["text"], result.report) == result


@pytest.mark.parametrize("attempts", [None, [], [{}], [{}, {}, {}], [None, None]])
def test_invalid_attempt_container_is_rejected(attempts):
    report = copy.deepcopy(extract(SequenceHTTP()).report)
    report["attempts"] = attempts
    with pytest.raises(ValueError):
        replay_report(TEXT, report)


def test_unknown_structure_id_can_only_be_corrected_to_trusted_scope():
    first = copy.deepcopy(FIRST)
    first["entities"][0]["structure_id"] = "invented"
    fixed = copy.deepcopy(GOOD)
    for items in fixed.values():
        for item in items:
            item["structure_id"] = "new"
    result = extract(
        SequenceHTTP(values=[first, fixed]), metadata={"structure_scopes": {"new": [11, 20]}}
    )
    assert result.entities[0].start == 15
    assert result.report["status"] == "complete"


def test_truncated_second_response_never_retries_or_accepts_complete_looking_json():
    class Truncated(SequenceHTTP):
        def request(self, *args):
            value = super().request(*args)
            if len(self.calls) == 2:
                value["choices"][0]["finish_reason"] = "length"
            return value

    http, audit = Truncated(), []
    with pytest.raises(ProviderFailure):
        extract(http, audit=audit)
    assert len(http.calls) == 2
    assert audit[-1]["correction"]["state"] == "failed"


def test_first_audit_counts_do_not_accept_boolean_as_integer():
    report = copy.deepcopy(extract(SequenceHTTP()).report)
    report["attempts"][0]["accepted_entities"] = False
    with pytest.raises(ValueError):
        replay_report(TEXT, report)
