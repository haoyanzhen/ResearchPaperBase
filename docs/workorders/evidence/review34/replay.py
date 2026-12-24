"""Offline Worker replay with archived text and local surrogate evidence identities."""

import json
from pathlib import Path

import pytest
from rpb.adapters.research_provider import CapacityProof, ResearchProvider
from test_analysis_provider import config, response
from test_review_worker import Store, empty, g, worker

root = Path(__file__).resolve().parents[1]
capture = root / "replay31/trial1/capture"


def read(path):
    return json.loads(path.read_bytes())


sources = json.loads(read(capture / "write.wire.json")["messages"][1]["content"])[
    "evidence"
]
passages = {
    key: g.Passage(
        {
            "id": key,
            "target": {"text_revision_id": key},
            "asset_id": source["asset_id"],
            "locator": {"start_offset": 0},
        },
        0,
        len(text),
        text,
    )
    for source in sources
    for key, text in source["passages"].items()
}
assert len(passages) == 79


def archived(group, stage):
    if group == "replay31":
        return read(capture / f"{stage}.response.json")
    return response("openai_chat", (root / group / stage / "output.txt").read_text())


@pytest.mark.parametrize(
    "group,stage,count",
    [
        ("replay31", "audit", None),
        ("flash32", "fixed", 4),
        ("flash32", "self", 5),
        ("max33", "fixed", 4),
        ("max33", "self", 9),
    ],
)
def test_replay(group, stage, count, monkeypatch, tmp_path):
    store = Store("chapter")
    store.job["config"] = config("openai_chat")
    store.job["config"]["parameters"]["max_output_tokens"] = 8192
    execution, _ = empty(monkeypatch, tmp_path, store)
    monkeypatch.setattr(g, "label_passages", lambda *args: passages)
    monkeypatch.setattr(g, "model_sources", lambda *args: sources)
    monkeypatch.setattr(worker, "register", lambda *args: None)
    writing = archived(group if stage == "self" else "replay31", "write")
    audit = archived(group, stage)
    calls = []

    class Offline:
        def request(
            self, host, path, secret, protocol, version, body, timeout, authorize
        ):
            with authorize():
                assert body["max_tokens"] == 8192
                calls.append(body["messages"][0]["content"])
            return [writing, audit][len(calls) - 1]

    def capacity(config, model):
        return CapacityProof(model, "offline", 200000, 8192, 128, lambda b: 7000)

    execution.provider = ResearchProvider(Offline(), capacity)
    assert execution.run_once()
    assert calls == [g.CHAPTER, g.CHAPTER_ASSESS]
    assert store.failure is None
    draft = json.loads(writing["choices"][0]["message"]["content"])["paragraphs"]
    proposal = store.result
    assert [p["text"] for p in draft] == [
        part.rsplit(" [", 1)[0] for part in proposal["markdown"].split("\n\n")
    ]
    assert {item["origin_evidence_id"] for item in proposal["evidence"]} == {
        label for p in draft for label in p["passages"]
    }
    assert proposal.get("review_incomplete", False) == (count is None)
    assert len(proposal["review_issues"]) == (count or 0)
    print(
        group,
        stage,
        "paragraphs",
        len(draft),
        "references",
        len(proposal["evidence"]),
        "issues",
        count,
    )
