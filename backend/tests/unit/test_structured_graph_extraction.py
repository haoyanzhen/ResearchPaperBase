"""Source IDs narrow exact matching; they never authorize invented spans or claims."""

import json

import pytest
from test_analysis_provider import HTTP, config, permit, response

from rpb.adapters.graph_extraction_provider import GraphExtractionProvider
from rpb.modules.knowledge.domain.graph_partial import (
    STRUCTURED_BOUNDARY_REVISION,
    STRUCTURED_REVISION,
    ExtractionRejected,
    resolve_partial,
)

TEXT = "Model 1\nModel 2\n"
SCOPES = {"table": (0, len(TEXT)), "first": (0, 7), "second": (8, 15)}


def proposal(**changes):
    return {
        "entities": [dict(kind="method", label="Model", structure_id="second", **changes)],
        "claims": [
            dict(
                source="asset",
                target=0,
                predicate="uses_method",
                quote="Model",
                structure_id="second",
            )
        ],
    }


def test_scope_is_applied_before_conditional_matching_and_claim_support():
    result = resolve_partial(
        TEXT, proposal(prefix="irrelevant"), revision=STRUCTURED_REVISION, structure_scopes=SCOPES
    )
    assert [(e.start, e.end) for e in result.entities] == [(8, 13)]
    assert [(c.start, c.end) for c in result.claims] == [(8, 13)]
    assert result.report["status"] == "complete"
    assert (
        resolve_partial(
            TEXT,
            result.report["proposal"],
            revision=result.report["revision"],
            structure_scopes=SCOPES,
        )
        == result
    )


@pytest.mark.parametrize("identity", ["made-up", "table", None, 12])
def test_unknown_or_still_ambiguous_scope_does_not_fall_back(identity):
    p = proposal()
    p["entities"][0]["structure_id"] = identity
    with pytest.raises(ExtractionRejected):
        resolve_partial(TEXT, p, revision=STRUCTURED_REVISION, structure_scopes=SCOPES)


def test_context_cannot_cross_scope_and_relation_must_support_same_occurrence():
    p = proposal()
    p["claims"][0]["structure_id"] = "first"
    result = resolve_partial(TEXT, p, revision=STRUCTURED_REVISION, structure_scopes=SCOPES)
    assert len(result.entities) == 1 and result.claims == []
    p = proposal()
    p["entities"][0].update(label="Model", structure_id="repeat", prefix="x")
    with pytest.raises(ExtractionRejected):
        resolve_partial(
            "xModelModel", p, revision=STRUCTURED_REVISION, structure_scopes={"repeat": (1, 11)}
        )


@pytest.mark.parametrize("revision", ["partial-items-v1", "partial-items-v2"])
def test_old_rules_reject_structure_fields_and_cannot_consume_new_scope(revision):
    with pytest.raises(ExtractionRejected):
        resolve_partial(TEXT, proposal(), revision=revision)
    with pytest.raises(ValueError):
        resolve_partial(TEXT, proposal(), revision=revision, structure_scopes=SCOPES)


@pytest.mark.parametrize(
    "protocol", ["openai_chat", "openai_responses", "anthropic_messages", "gemini_content"]
)
def test_provider_consumes_only_host_supplied_scopes(protocol):
    provider = GraphExtractionProvider(HTTP(response(protocol, json.dumps(proposal()))))
    result = provider.extract_with_report(
        config(protocol), "custom-model", "secret", TEXT, {"structure_scopes": SCOPES}, permit
    )
    assert (
        result.entities[0].start == 8 and result.report["revision"] == STRUCTURED_BOUNDARY_REVISION
    )


@pytest.mark.parametrize("verifier", [None, "fixed-source"])
def test_json_operation_mode_changes_frozen_profile(verifier):
    from rpb.adapters.knowledge_vector_builder import vector_build_profile

    run = {
        "config_snapshot": {"model_selection": {"model_id": "test"}, "config_revision": "r1"},
        "model_config": {},
    }
    assert (
        vector_build_profile(run, {"profile_id": "e5"}, table_verifier=verifier)[
            "extractor_prompt_revision"
        ]
        == "single-slice-mentions-prompt-v3"
    )


@pytest.mark.parametrize("old", ["single-slice-prompt-v5", "single-slice-prompt-v6"])
def test_json_mode_profile_never_matches_prior_plain_json_prompt(old):
    from rpb.adapters.knowledge_baseline_papers import content_digest
    from rpb.adapters.knowledge_vector_builder import vector_build_profile

    run = {
        "config_snapshot": {"model_selection": {"model_id": "test"}, "config_revision": "r1"},
        "model_config": {},
    }
    current = vector_build_profile(run, {"profile_id": "e5"}, table_verifier="source")
    assert content_digest(current) != content_digest({**current, "extractor_prompt_revision": old})
