"""A bounded fact row binds its own endpoints and its full verbatim evidence."""

import json

import pytest
from test_analysis_provider import HTTP, config, permit, response
from test_construction_inputs import valid_input

from rpb.adapters.graph_extraction_provider import GraphExtractionProvider
from rpb.adapters.knowledge_vector_builder import vector_build_profile
from rpb.adapters.llm_provider import ProviderFailure
from rpb.modules.construction.domain.runs import RunInputError, start_input

META = {
    "graph_extraction_strategy": "evidence-first-v1",
    "graph_schema_revision": "entity-mentions-v2",
    "scientific_assertion_revision": "direct-clause-v1",
}
QUOTE = "The period is 2 ± 0.1 d, consistent with but less precise than spectroscopy."
TEXT = "The period may vary. " + QUOTE
ROW = dict(
    quote=QUOTE,
    predicate="related_to",
    source_kind="concept",
    source="period",
    target_kind="method",
    target="spectroscopy",
)


def test_strategy_is_opt_in_and_changes_build_identity():
    request = valid_input()
    assert "graph_extraction_strategy" not in start_input(request)
    selected = {"graph_extraction_strategy": "evidence-first-v1"}
    assert start_input(request | selected)["graph_extraction_strategy"] == "evidence-first-v1"
    for invalid in ("", "evidence-first-v3", None, True, []):
        with pytest.raises(RunInputError):
            start_input(request | {"graph_extraction_strategy": invalid})
    run = {"config_snapshot": {"model_selection": {}, "config_revision": "r1"}, "model_config": {}}
    profile = vector_build_profile(run, {"profile_id": "test"})
    run["config_snapshot"].update(selected)
    current = vector_build_profile(run, {"profile_id": "test"})
    assert current["extractor_prompt_revision"] == "single-slice-evidence-first-v1"
    assert current["graph_extraction_strategy"] == selected["graph_extraction_strategy"]
    assert profile["extractor_prompt_revision"] == "single-slice-mentions-prompt-v3"
    assert "graph_extraction_strategy" not in profile


@pytest.mark.parametrize(
    "protocol", ["openai_chat", "openai_responses", "gemini_content", "anthropic_messages"]
)
def test_endpoints_bound_inside_each_quoted_fact(protocol):
    http = HTTP(response(protocol, json.dumps({"rows": [ROW]})))
    result = GraphExtractionProvider(http).extract_with_report(
        config(protocol), "model", "secret", TEXT, META, permit
    )
    assert result.report["status"] == "complete"
    assert len(result.claims) == 1
    claim = result.claims[0]
    assert TEXT[claim.start : claim.end] == QUOTE
    by_id = {m.id: m for m in result.mentions}
    source, target = by_id[claim.source_mention], by_id[claim.target_mention]
    assert source.entity_id == claim.source and target.entity_id == claim.target
    assert TEXT[source.start : source.end] == "period" and source.start == TEXT.rindex("period")
    assert TEXT[target.start : target.end] == "spectroscopy"
    if protocol == "openai_chat":
        schema = http.calls[0][5]["response_format"]["json_schema"]["schema"]
        assert schema["properties"]["rows"]["maxItems"] == 8


@pytest.mark.parametrize(
    "value", [{"rows": [ROW] * 9}, {"rows": [{"quote": QUOTE}]}, {"rows": [], "extra": 1}]
)
def test_provider_rejects_invalid_or_over_limit_complete_responses(value):
    http = HTTP(response("openai_responses", json.dumps(value)))
    with pytest.raises(ProviderFailure):
        GraphExtractionProvider(http).extract_with_report(
            config("openai_responses"), "model", "secret", TEXT, META, permit
        )
    assert len(http.calls) == 1


def test_document_edges_and_partial_source_rejection_do_not_repair_wrong_locations():
    http = HTTP(
        response(
            "openai_chat",
            json.dumps(
                {
                    "rows": [
                        {
                            **ROW,
                            "predicate": "mentions",
                            "source_kind": "chunk",
                            "source": "",
                            "target": "period",
                            "target_kind": "concept",
                        },
                        {**ROW, "target": "outside"},
                    ]
                }
            ),
        )
    )
    result = GraphExtractionProvider(http).extract_with_report(
        config("openai_chat"), "model", "secret", TEXT, META, permit
    )
    assert result.report["status"] == "partial" and len(result.claims) == 1
    assert result.claims[0].source == "chunk" and result.claims[0].source_mention is None


@pytest.mark.parametrize(
    "metadata",
    [
        {"graph_schema_revision": "entity-mentions-v2"},
        META | {"structure_scopes": {"table": [0, len(TEXT)]}},
    ],
)
def test_legacy_or_structured_source_preserves_existing_wire_protocol(metadata):
    http = HTTP(response("openai_chat", '{"entities":[],"mentions":[],"claims":[]}'))
    result = GraphExtractionProvider(http).extract_with_report(
        config("openai_chat"), "model", "secret", TEXT, metadata, permit
    )
    assert result.report["status"] == "complete"
    assert http.calls[0][5]["response_format"] == {"type": "json_object"}


def test_truncated_json_still_fails_even_if_partial_body_looks_valid():
    http = HTTP(
        {
            "choices": [
                {"finish_reason": "length", "message": {"content": json.dumps({"rows": [ROW]})}}
            ]
        }
    )
    with pytest.raises(ProviderFailure):
        GraphExtractionProvider(http).extract_with_report(
            config("openai_chat"), "model", "secret", TEXT, META, permit
        )
    assert len(http.calls) == 1


def test_versioned_exact_row_deduplication_replays_original_evidence_and_direction():
    import copy

    from rpb.modules.knowledge.domain.graph_correction import replay_report

    original = ROW
    second = dict(ROW, quote="Independent spectroscopy confirms this period.")
    text = TEXT + " " + second["quote"]
    rows = [original, dict(reversed(list(original.items()))), second]

    def sample(strategy):
        http = HTTP(response("openai_chat", json.dumps({"rows": rows})))
        return GraphExtractionProvider(http).extract_with_report(
            config("openai_chat"),
            "model",
            "secret",
            text,
            {**META, "graph_extraction_strategy": strategy},
            permit,
        )

    prior = sample("evidence-first-v1")
    assert len(prior.claims) == 3 and "evidence_row_normalization" not in prior.report
    result = sample("evidence-first-v2")
    assert len(result.claims) == 2 and len(result.mentions) == 4
    audit = result.report["evidence_row_normalization"]
    assert (
        audit["input_rows"] == rows
        and audit["row_to_claim"] == [0, 0, 1]
        and audit["duplicates_removed"] == 1
    )
    assert replay_report(text, result.report) == result
    for key, value in (
        ("duplicates_removed", 2),
        ("row_to_claim", [0, 1, 1]),
        ("input_rows", [second]),
    ):
        altered = copy.deepcopy(result.report)
        altered["evidence_row_normalization"][key] = value
        with pytest.raises(ValueError):
            replay_report(text, altered)


def test_location_only_correction_keeps_original_rows_and_dedup_audit():
    from rpb.modules.knowledge.domain.graph_correction import replay_report

    text = "First: Alpha. Second: Alpha."
    row = dict(
        quote="Alpha",
        source_kind="chunk",
        source="",
        target_kind="concept",
        target="Alpha",
        predicate="mentions",
    )
    corrected = {
        "entities": [dict(id="e0-target", kind="concept", label="Alpha")],
        "mentions": [dict(id="m0-target", entity_id="e0-target", quote="Alpha", prefix="Second: ")],
        "claims": [
            dict(
                source="chunk",
                target="e0-target",
                target_mention="m0-target",
                predicate="mentions",
                quote="Alpha",
                prefix="Second: ",
            )
        ],
    }

    class CorrectionHTTP:
        calls = 0

        def request(self, *args):
            with args[-1]():
                self.calls += 1
                body = args[5]
                assert body["response_format"]["type"] == (
                    "json_schema" if self.calls == 1 else "json_object"
                )
                returned = {"rows": [row, row]} if self.calls == 1 else corrected
                return response("openai_chat", json.dumps(returned))

    http = CorrectionHTTP()
    result = GraphExtractionProvider(http).extract_with_report(
        config("openai_chat"),
        "model",
        "secret",
        text,
        META | {"graph_extraction_strategy": "evidence-first-v2"},
        permit,
    )
    assert http.calls == 2 and result.claims[0].start == text.rindex("Alpha")
    assert result.report["evidence_row_normalization"]["duplicates_removed"] == 1
    assert replay_report(text, result.report) == result
