"""Validate that stored chunks cover their protected text and keep source locators."""

import hashlib
from typing import Any

from rpb.adapters.knowledge_object_stage import validated_locators
from rpb.modules.account_config.application.ports import AccountError


def verify_chunk_closure(
    text: str,
    obj: Any,
    source_kind: str,
    rows: list[Any],
    *,
    table_manifest_digests: set[str] | None = None,
) -> None:
    locations = validated_locators(obj["locators"], text, source_kind)
    if not rows or not text.strip():
        raise AccountError("STORAGE_FILE_UNAVAILABLE", 410)
    covered = 0
    for row in sorted(rows, key=lambda item: (item["start_offset"], item["end_offset"])):
        start, end = row["start_offset"], row["end_offset"]
        binding = row.get("table_structure")
        structured = bool(
            table_manifest_digests
            and isinstance(binding, dict)
            and binding.get("manifest_digest") in table_manifest_digests
            and binding.get("role") in {"prose", "vector_child", "graph_source"}
            and row["chunker_revision"]
            == (
                "logical-table-source-v1:"
                if binding["role"] == "graph_source"
                else "paragraph-token-table-v3:"
            )
            + binding["manifest_digest"]
        )
        if (
            type(start) is not int
            or type(end) is not int
            or start < 0
            or (start > covered and (not structured or text[covered:start].strip()))
            or not start < end <= len(text)
            or row["text_revision_id"] != obj["id"]
            or row["asset_revision"]
            != obj[
                "material_revision_id" if source_kind == "material_text" else "paper_revision_id"
            ]
            or row["source_kind"] != source_kind
            or (
                not structured
                and row["chunker_revision"]
                not in {"paragraph-token-v1", "paragraph-token-table-gate-v2"}
            )
            or row["dependencies"] != obj["dependencies"]
            or hashlib.sha256(text[start:end].encode()).hexdigest() != row["text_digest"]
        ):
            raise AccountError("STORAGE_FILE_UNAVAILABLE", 410)
        expected = [
            {
                "start_offset": max(start, loc["start_offset"]),
                "end_offset": min(end, loc["end_offset"]),
                "page": loc["page"],
            }
            for loc in locations
            if loc["start_offset"] < end and loc["end_offset"] > start
        ]
        if row["locators"] != expected:
            raise AccountError("STORAGE_FILE_UNAVAILABLE", 410)
        covered = max(covered, end)
    if covered != len(text) and (not table_manifest_digests or text[covered:].strip()):
        raise AccountError("STORAGE_FILE_UNAVAILABLE", 410)
