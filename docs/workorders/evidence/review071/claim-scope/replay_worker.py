"""Compare system instructions while preserving a captured authorized ReviewWorker request."""

import argparse
import hashlib
import json
from pathlib import Path
from urllib.request import Request, urlopen

from rpb.adapters import review_generation as g
from rpb.adapters.research_provider import parse_review_json


def digest(x):
    return hashlib.sha256(x.encode()).hexdigest()


def write(path, x):
    path.write_text(json.dumps(x, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=["CHAPTER", "CHAPTER_ASSESS"])
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    here = Path(__file__).resolve().parent
    wire = json.loads(
        (here.parent / "live" / f"v2-request-{args.operation}.json").read_text()
    )
    baseline = json.loads((here / "baseline-prompts.json").read_text())
    body = wire["payload"]
    assert body["model"] == "qwen3.8-27b"
    assert [v["role"] for v in body["messages"]] == ["system", "user"]
    current = getattr(g, args.operation)
    assert current in g.JSON_PROMPTS
    source_hash = digest(body["messages"][1]["content"])
    validator = g.ChapterDraft if args.operation == "CHAPTER" else g.ChapterAssessment
    for label, system in (
        ("baseline", baseline[args.operation]),
        ("candidate", current),
    ):
        if body["messages"][0]["content"] == system:
            reply = wire["response"]
            origin = "recorded ReviewWorker response"
        else:
            payload = dict(
                body,
                messages=[{"role": "system", "content": system}, body["messages"][1]],
            )
            req = Request(
                "http://127.0.0.1:18000/v1/chat/completions",
                data=json.dumps(payload).encode(),
                headers={"Content-Type": "application/json"},
            )
            with urlopen(req, timeout=180) as r:
                reply = json.load(r)
            origin = "replay with identical user message and sampling parameters"
        value = {
            "user_sha256": source_hash,
            "system_sha256": digest(system),
            "origin": origin,
            "response": reply,
        }
        write(args.output / (label + ".json"), value)
        assert (
            reply["model"] == body["model"]
            and reply["choices"][0]["finish_reason"] == "stop"
        )
        try:
            validator.model_validate(parse_review_json(reply["choices"][0]["message"]["content"]))
        except ValueError as exc:
            print(label, "invalid structured response", type(exc).__name__,flush=True)
            if label == "candidate":
                raise
            continue
        print(label, value["origin"], source_hash, flush=True)


if __name__ == "__main__":
    main()
