"""Local E demo configuration, capacity binding and public response projection."""

import runpy
from contextlib import nullcontext
from pathlib import Path

import pytest
from test_analysis_provider import config

from rpb.adapters.llm_provider import ProviderFailure
from rpb.adapters.research_dispatch import policy
from rpb.adapters.research_local import (
    BASE,
    CONTEXT,
    FREE_TARIFF,
    MODEL,
    LocalHTTP,
    LocalResearchProvider,
    enable_local_research,
)
from rpb.adapters.research_turns import research_report, retrieval_sources


def test_local_activation_requires_e5_and_free_profile(monkeypatch):
    for key in (
        "RPB_RESEARCH_STRATEGY",
        "RPB_RESEARCH_TARIFF",
        "RPB_EMBEDDING_PYTHON",
        "RPB_RESEARCH_AGENT_DISABLED",
        "RPB_RESEARCH_DELIVERY",
    ):
        monkeypatch.setenv(key, "")
        monkeypatch.delenv(key)
    assert policy() == {"research_strategy": "B"}
    with pytest.raises(SystemExit):
        enable_local_research()
    monkeypatch.setenv("RPB_EMBEDDING_PYTHON", "/offline/python")
    monkeypatch.setenv("RPB_EMBEDDING_MODEL_DIR", "/offline/model")
    enable_local_research()
    assert policy() == {"research_strategy": "E", "agent_tariff": FREE_TARIFF}
    monkeypatch.setenv("RPB_RESEARCH_STRATEGY", "B")
    with pytest.raises(SystemExit):
        enable_local_research()


def test_demo_only_passes_explicit_settings(monkeypatch):
    demo = Path(__file__).resolve().parents[3] / "scripts/run_storage_tests.py"
    for key in (
        "RPB_LOCAL_RESEARCH",
        "RPB_EMBEDDING_PYTHON",
        "RPB_RESEARCH_AGENT_DISABLED",
        "RPB_RESEARCH_DELIVERY",
        "RPB_DATABASE_URL",
        "RPB_TEST_TARGET",
        "PGHOST",
        "DATABASE_URL",
    ):
        monkeypatch.setenv(key, "demo-test")
    settings = runpy.run_path(str(demo))["demo_environment"]()
    assert {k for k, value in settings.items() if value == "demo-test"} == {
        "RPB_LOCAL_RESEARCH",
        "RPB_EMBEDDING_PYTHON",
        "RPB_RESEARCH_AGENT_DISABLED",
        "RPB_RESEARCH_DELIVERY",
    }


@pytest.mark.parametrize("endpoint", ["https://example.org", BASE + "/v2", BASE + "@other"])
def test_local_transport_never_forwards_to_another_service(endpoint):
    with pytest.raises(ProviderFailure):
        LocalHTTP().request(
            endpoint, "/chat/completions", "", "openai_chat", "", {"model": MODEL}, 1
        )


@pytest.mark.parametrize(
    "path,protocol,model",
    [
        ("/chat/completions", "openai_chat", "other"),
        ("/chat/completions", "openai_responses", MODEL),
        ("/other", "openai_chat", MODEL),
    ],
)
def test_local_rejects_unapproved_delivery(monkeypatch, path, protocol, model):
    def unexpected(*args, **kwargs):
        pytest.fail("unapproved request reached transport")

    monkeypatch.setattr("rpb.adapters.llm_provider.HTTPProvider.request", unexpected)
    with pytest.raises(ProviderFailure):
        LocalHTTP().request(BASE + "/v1", path, "", protocol, "", {"model": model}, 1)


@pytest.mark.parametrize("fault", ["root", "version", "mode", "count", "model", "endpoint", None])
@pytest.mark.parametrize("linux", [False, True])
def test_local_proof_checks_before_using_token_count(fault, linux):
    expected = "http://127.0.0.1:8000" if linux else BASE

    class Controlled(LocalHTTP):
        def request(self, base, path, secret, protocol, api_version, body, timeout, authorize):
            assert base == expected and authorize is nullcontext
            if path == "/v1/models":
                return {
                    "data": [
                        {
                            "id": MODEL,
                            "max_model_len": CONTEXT,
                            "root": "other"
                            if fault == "root"
                            else "/data/llm_models/Qwen3.8-27B-FP8",
                        }
                    ]
                }
            if path == "/version":
                return {"version": "unknown" if fault == "version" else "0.28.0"}
            assert path == "/tokenize"
            assert body["chat_template_kwargs"] == {"enable_thinking": False}
            return {"count": True if fault == "count" else 57, "max_model_len": CONTEXT}

    settings = config("openai_chat")
    settings["base_url"] = expected + ("/v2" if fault == "endpoint" else "/v1")
    if fault != "mode":
        settings["parameters"]["custom_params"] = {"reasoning_effort": "none"}
    with pytest.raises(ProviderFailure) if fault else nullcontext():
        capacity = LocalResearchProvider(Controlled(linux_member=linux)).capacity(
            settings, "other" if fault == "model" else MODEL, (), "test", authorize=nullcontext
        )
        assert capacity.count_request([]) == 57


@pytest.mark.parametrize("status", ["failed", "running", "cancelled", "succeeded"])
def test_only_reviewed_e_counts_are_exposed(status):
    summary = {"questions": 2, "unresolved": 1, "stop": "limit", "private": "forbidden"}
    data = {
        "research_strategy": "E",
        "accepted_text": "answer",
        "retrieval_trace": {"agent_summary": summary, "followup_searches": 2},
    }
    row = {"status": status, "payload": data}
    expected = {"questions": 2, "unresolved": 1, "stop": "limit", "searches": 2}
    assert research_report(row) == ({"research_report": expected} if status == "succeeded" else {})
    for key, value in (("no_evidence", True), ("research_strategy", "B+"), ("accepted_text", None)):
        assert not research_report({**row, "payload": {**data, key: value}})
    for key, value in (("questions", True), ("unresolved", 3), ("stop", "raw model text")):
        summary[key] = value
        assert not research_report(row)
        summary[key] = expected[key]


def test_sources_describe_only_successfully_packed_context():
    payload = {
        "accepted_text": "answer",
        "evidence_items": [
            {"channels": ["vector", "lexical", "private"], "graph_paths": [{"secret": 1}]},
            {"channels": ["vector"], "graph_paths": []},
        ],
    }
    row = {"status": "succeeded", "payload": payload}
    assert retrieval_sources(row) == {"retrieval_sources": ["vector", "lexical", "graph"]}
    for status in ("failed", "cancelled", "running", "waiting_user"):
        assert not retrieval_sources({**row, "status": status})
    for invalid in ({"no_evidence": True}, {"accepted_text": None}, {"evidence_items": None},
                    {"evidence_items": [{"channels": "vector", "graph_paths": "secret"}]}):
        assert not retrieval_sources({**row, "payload": {**payload, **invalid}})
    payload["evidence_items"] = [{"channels": ["lexical"], "graph_paths": []}]
    assert retrieval_sources(row) == {"retrieval_sources": ["lexical"]}


def test_member_worker_uses_the_linux_layout_and_private_offline_environment(monkeypatch, tmp_path):
    import shlex

    repo = Path(__file__).resolve().parents[3]
    unit = (repo / "deploy/rpb-member-research.service").read_text()
    command = shlex.split(unit.split("ExecStart=")[1].splitlines()[0])
    assert command[1:] == [
        "scripts/run_member_research.py", "--root", "%h/.local/share/rpb-member-1212",
        "--database", "rpb_test_linux_member_1212", "--mode", "serve",
    ]
    assert "RPB_DATABASE_URL" not in unit and "RPB_LOCAL_RESEARCH" not in unit
    member = runpy.run_path(str(repo / command[1]))
    monkeypatch.setenv("RPB_EMBEDDING_MODEL_DIR", str(tmp_path))
    monkeypatch.setenv("RPB_EMBEDDING_PYTHON", "/env/bin/python")
    monkeypatch.setenv("RPB_DATABASE_URL", "private")
    monkeypatch.setenv("RPB_RESEARCH_TARIFF", "private")
    factory = member["embedding"]
    monkeypatch.setitem(factory.__globals__, "LocalEmbeddings", lambda *args: args)
    cmd, env, permit = factory(nullcontext)
    assert cmd == ["/env/bin/python", str(repo / "embedding-runtime/worker.py")]
    assert permit is nullcontext
    assert set(env) == {
        "HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE",
        "RPB_EMBEDDING_MODEL_DIR", "RPB_EMBEDDING_WEIGHTS_SHA256",
    }
    assert env["HF_HUB_OFFLINE"] == env["TRANSFORMERS_OFFLINE"] == "1"
    monkeypatch.setenv("RPB_EMBEDDING_PYTHON", "python")
    with pytest.raises(ValueError, match="offline"):
        factory(nullcontext)


def test_linux_member_opt_in_never_expands_mac_endpoint(monkeypatch):
    script = Path(__file__).resolve().parents[3] / "scripts/run_member_research.py"
    provider = runpy.run_path(str(script))["member_provider"]
    monkeypatch.delenv("RPB_MEMBER_QWEN", raising=False)
    assert not provider().http.allowed_internal
    monkeypatch.setenv("RPB_MEMBER_QWEN", "1")
    linux = provider()
    assert isinstance(linux, LocalResearchProvider)
    assert linux.http.allowed_internal == {("127.0.0.1", 8000)}
    assert LocalHTTP().allowed_internal == {("127.0.0.1", 18000)}
    for http, wrong in [(linux.http, BASE), (LocalHTTP(), linux.http.base)]:
        with pytest.raises(ProviderFailure):
            http.request(wrong, "/version", "", "openai_chat", "", None, 2)
        with pytest.raises(ProviderFailure):
            http.request(http.base, "/not-permitted", "", "openai_chat", "", None, 2)
