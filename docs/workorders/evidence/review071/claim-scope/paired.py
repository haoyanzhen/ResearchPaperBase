"""Replay saved chapter source passages with the original and revised Review prompts."""

import argparse
import hashlib
import json
import re
from pathlib import Path
from urllib.request import Request, urlopen

from rpb.adapters import review_generation as g
from rpb.adapters.research_provider import parse_review_json

parser = argparse.ArgumentParser()
parser.add_argument(
    "--output", type=Path, required=True, help="New directory for all eight calls"
)
opts = parser.parse_args()
out = Path(__file__).resolve().parent
opts.output.mkdir(parents=True, exist_ok=False)
live = out.parent / "live"


def load(path):
    return json.loads(path.read_text())


def save(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2))


outline = load(live / "outline.json")
prior = load(out / "baseline-prompts.json")
(model,) = load(live / "models.json")
topic = "光学干涉测量在天文学和天体测量中的应用"
for idx in (1, 2):
    orig = load(live / f"chapter-{idx}-draft.json")
    plan = outline["chapters"][idx - 1]
    keys = ("title", "type", "key_points")
    brief = dict(
        topic=topic,
        scope="比较光学直接成像与干涉测量的优势条件和局限；特点与天文学和天体测量应用；未来模式及其实证、实验和提案界限。",
        requirements="按三个问题分成三个必需章节。按已给证据区分观测、实验和预测，每段引用并指出证据不足。",
        confirmed_outline=dict(
            title=outline["title"],
            abstract_prompt=outline["abstract_prompt"],
            chapters=[{k: p[k] for k in keys} for p in outline["chapters"]],
        ),
        assigned_chapter={k: plan[k] for k in keys},
    )
    evidence = []
    for j in range(1, len(orig["evidence"]) + 1):
        record = load(live / f"chapter-{idx}-evidence-{j}.json")
        assert record["id"] == orig["evidence"][j - 1]["id"]
        evidence.append(
            {
                "asset_id": record["asset_id"],
                "source_kind": record["text_source_kind"],
                "passages": {f"P{j}": record["excerpt"]},
            }
        )
    evidence_file = opts.output / f"input-{idx}.json"
    save(
        evidence_file,
        {"brief": brief, "version": orig["knowledge_version_id"], "evidence": evidence},
    )
    original_chapter = orig["content"]["content"]
    paragraphs = []
    for para in original_chapter.split("\n\n"):
        markers = re.findall(r"\[(\d+)\]", para)
        paragraphs.append(
            {
                "text": re.sub(r"\s*\[\d+\]", "", para).strip(),
                "passages": ["P" + v for v in markers],
            }
        )
    original_chapter = g.ChapterDraft.model_validate(
        {"paragraphs": paragraphs}
    ).model_dump()
    for kind, prompt, query, schema in (
        ("draft", "CHAPTER", brief, g.ChapterDraft),
        (
            "audit-original",
            "CHAPTER_ASSESS",
            {"brief": brief, "chapter": original_chapter},
            g.ChapterAssessment,
        ),
    ):
        human = json.dumps(
            {"question": json.dumps(query, ensure_ascii=False), "evidence": evidence},
            ensure_ascii=False,
        )
        for phase, instructions in [
            ("before", prior[prompt]),
            ("after", getattr(g, prompt)),
        ]:
            path = opts.output / f"{idx}-{kind}-{phase}.json"
            body = {
                "model": model,
                "messages": [
                    {"role": "system", "content": instructions},
                    {"role": "user", "content": human},
                ],
                "temperature": 0,
                "reasoning_effort": "none",
                "max_tokens": 8192,
                "response_format": {"type": "json_object"},
            }
            req = Request(
                "http://127.0.0.1:18000/v1/chat/completions",
                data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json"},
            )
            with urlopen(req, timeout=150) as r:
                reply = json.load(r)
            choice = reply["choices"][0]
            assert reply["model"] == model and choice["finish_reason"] == "stop"
            save(path.with_suffix(".raw.json"), reply)
            try:
                parsed = schema.model_validate(
                    parse_review_json(choice["message"]["content"])
                )
            except ValueError as exc:
                print(
                    path.name,
                    "invalid structured response",
                    type(exc).__name__,
                    flush=True,
                )
                if phase == "after":
                    raise
                continue
            if kind == "draft":
                assert all(
                    k in {f"P{j}" for j in range(1, len(evidence) + 1)}
                    for para in parsed.paragraphs
                    for k in para.passages
                )
            save(
                path,
                {
                    "model": reply["model"],
                    "request_id": reply["id"],
                    "prompt_sha256": hashlib.sha256(instructions.encode()).hexdigest(),
                    "finish_reason": choice["finish_reason"],
                    "response": parsed.model_dump(),
                    "usage": reply["usage"],
                },
            )
            print(path.name, flush=True)
