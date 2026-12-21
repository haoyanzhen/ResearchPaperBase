"""Explicit live, synthetic-only paired comparison of the R14 Agent and direct generation."""

import argparse
import hashlib
import http.client
import json
import os
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from pathlib import Path

from client import MODELS, QWEN, ROOT, SUPPORTED_MODELS, RemoteError, generate
from rpb.adapters.llm_provider import ProviderFailure
from rpb.adapters.research_agent import ResearchAgent
from rpb.adapters.research_agent_prompts import PartialText

SOURCE = ROOT.parents[1] / "docs/workorders/evidence/dr-value15/fixed.json"
DEST = ROOT.parents[1] / "docs/workorders/evidence/dr-model15/results"
HASH = "7d4035691864930ce61fcfb90a889187aafb4f37aa4d5b5308ee7ba5f26b5b2e"


def dataset():
    raw = SOURCE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != HASH:
        raise ValueError("Original synthetic benchmark required")
    return json.loads(raw)


class Provider:
    def __init__(self, model):
        self.model = model
        self.events = []

    def call(self, stage, system, content):
        start = time.monotonic()
        event = {"stage": stage}
        self.events.append(event)
        try:
            text, usage = generate(
                self.model,
                system,
                content,
                stage in ("agent_plan", "agent_review", "agent_revision"),
            )
            event.update(usage)
            if usage["finish"] == "length":
                if stage not in ("direct", "agent_synthesis"):
                    raise ProviderFailure("PROVIDER_RESPONSE_INVALID")
                text = PartialText(text)
            if stage in ("agent_synthesis", "direct"):
                event["answer"] = text
            else:
                try:
                    obj = json.loads(text)
                    event["response"] = {
                        k: obj[k]
                        for k in ("questions", "action", "issues", "edits")
                        if k in obj
                    }
                except (ValueError, TypeError, RecursionError):
                    event["invalid"] = True
            return text
        finally:
            event["seconds"] = round(time.monotonic() - start, 3)

    def _complete(
        self,
        config,
        model,
        secret,
        history,
        task,
        sources,
        authorize,
        record,
        system,
        stage,
    ):
        return self.call(
            stage,
            system,
            json.dumps({"question": task, "evidence": sources}, ensure_ascii=False),
        )


def run_case(model, c, prompt, arm):
    q = c["question"]
    docs = c["docs"]
    service = Provider(model)
    start = time.monotonic()
    result = {"model": model, "question": q, "arm": arm, "events": service.events}
    if arm == "direct":
        papers = "\n\n".join(f"[{i}] {t}" for i, t in enumerate(docs, 1))
        result["answer"] = service.call("direct", prompt, papers + "\n\n" + q)
    else:
        evidence = [
            {
                "excerpt": t,
                "evidence": {
                    "id": f"paper-{i}",
                    "locator": {"start_offset": 0, "end_offset": len(t)},
                },
            }
            for i, t in enumerate(docs, 1)
        ]
        agent = ResearchAgent(service, "E", {}, model, "", (), q)
        agent.advisory = True
        agent.plan(evidence, nullcontext, None)
        # Complete paper set already available; no additional lookup or data export.
        out = []
        answer = agent.generate(
            {},
            model,
            "",
            (),
            q,
            evidence,
            nullcontext,
            out.append,
            record_capacity=None,
        )
        if out != [answer]:
            raise ValueError("Expected exactly one publication")
        refs = []
        for item in answer.citations:
            source = item["evidence"]
            num = int(source["origin_evidence_id"].removeprefix("paper-"))
            loc = source["locator"]
            x, y = loc["start_offset"], loc["end_offset"]
            if not (
                1 <= num <= len(docs)
                and 0 <= x < y <= len(docs[num - 1])
                and docs[num - 1][x:y] == item["excerpt"]
            ):
                raise ValueError("Citation mismatch")
            refs.append([num, x, y])
        result.update(answer=answer, refs=refs, delivery=agent.delivery_summary)
    result["seconds"] = round(time.monotonic() - start, 3)
    return result


def validate(r, c, model, arm):
    if (
        not isinstance(r, dict)
        or r.get("model") != model
        or r.get("question") != c["question"]
        or r.get("arm") != arm
    ):
        raise ValueError("Result identity mismatch")
    if (
        not isinstance(r.get("answer"), str)
        or not r["answer"].strip()
        or r["seconds"] <= 0
    ):
        raise ValueError("Empty result")
    events = r["events"]
    stages = [e["stage"] for e in events]
    if arm == "direct":
        if stages != ["direct"] or r["answer"] != events[0]["answer"]:
            raise ValueError("Direct answer mismatch")
    else:
        if not (
            stages[:2] == ["agent_plan", "agent_synthesis"]
            and "agent_review" in stages
            and r["delivery"]["paragraphs"] >= 1
        ):
            raise ValueError("Invalid agent path")
        for n, x, y in r["refs"]:
            if not (1 <= n <= len(c["docs"]) and 0 <= x < y <= len(c["docs"][n - 1])):
                raise ValueError("Invalid source")


def persist(dest, record):
    with tempfile.NamedTemporaryFile(dir=dest.parent, mode="w", delete=False) as tmp:
        path = Path(tmp.name)
        try:
            json.dump(record, tmp, ensure_ascii=False, indent=2)
            tmp.flush()
            os.link(path, dest)
        finally:
            path.unlink(missing_ok=True)


def qwen_choice(key, question, arm):
    prompt = (
        f"{QWEN} {key} {arm}: {question}\n"
        "Run this test? [y] run / [n] skip / [Enter] stop prompting: "
    )
    try:
        return input(prompt).strip().lower()
    except EOFError:
        return ""


def main():
    parser = argparse.ArgumentParser(
        description=f"Defaults: {', '.join(MODELS)}. {QWEN} requires interactive selection per test."
    )
    parser.add_argument("--live-synthetic", action="store_true", required=True)
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument("--model", choices=SUPPORTED_MODELS, help="Run only this model")
    args = parser.parse_args()
    data = dataset()
    jobs = []
    interactive = []
    for i, (key, c) in enumerate(data["cases"].items()):
        if args.pilot and i > 0:
            break
        for model in [args.model] if args.model else MODELS:
            for arm in ["direct", "agent"] if i % 2 == 0 else ["agent", "direct"]:
                queue = interactive if model == QWEN else jobs
                queue.append((key, c, model, arm))

    prompting = sys.stdin.isatty()
    pending = 0

    def one(job):
        nonlocal prompting, pending
        key, c, model, arm = job
        dest = DEST / model / arm / (key + ".json")
        try:
            if dest.exists():
                validate(json.loads(dest.read_text()), c, model, arm)
                return True
            if model == QWEN:
                choice = qwen_choice(key, c["question"], arm) if prompting else ""
                if choice != "y":
                    prompting = choice == "n"
                    pending += 1
                    return False
            dest.parent.mkdir(exist_ok=True, parents=True)
            r = run_case(model, c, data["prompt"], arm)
            validate(r, c, model, arm)
            persist(dest, r)
            print(key, model, arm, len(r["events"]), r["seconds"], flush=True)
            return True
        except (
            OSError,
            http.client.HTTPException,
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            RemoteError,
            ProviderFailure,
        ) as exc:
            print(
                key,
                model,
                arm,
                "FAILED",
                str(exc) if isinstance(exc, RemoteError) else type(exc).__name__,
                flush=True,
            )
            return False

    with ThreadPoolExecutor(max_workers=6) as pool:
        ok = sum(pool.map(one, jobs))
    ok += sum(map(one, interactive))
    if pending:
        print(QWEN, "pending", pending, "interactive tests")
    total = len(jobs) + len(interactive)
    print("complete", ok, "of", total)
    return int(ok != total)


if __name__ == "__main__":
    raise SystemExit(main())
