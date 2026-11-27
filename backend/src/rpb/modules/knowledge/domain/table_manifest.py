"""Immutable source-bound structure payloads; serialization is not verification.

Only a trusted source verifier may supply a manifest to construction. In
particular a digest is an integrity binding, never a publication permission.
"""

import hashlib
import json
from dataclasses import asdict, dataclass

from rpb.modules.knowledge.domain.table_grid import CellSpan, HeaderScope, TableGrid
from rpb.modules.knowledge.domain.table_notes import TableNoteReference
from rpb.modules.knowledge.domain.table_structure import TableBlock, TableRegion, validate_tables

REVISION = "source-bound-table-manifest-v1"
MAX_BYTES = 8_000_000


@dataclass(frozen=True)
class TableManifest:
    pdf_digest: str
    text_digest: str
    text_revision: str
    verifier_revision: str
    tables: tuple[TableBlock, ...]


def _digest(value: str) -> bool:
    return (
        isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)
    )


def freeze_manifest(text: str, manifest: TableManifest) -> tuple[dict, str]:
    if (
        not _digest(manifest.pdf_digest)
        or not _digest(manifest.text_digest)
        or manifest.text_digest != hashlib.sha256(text.encode()).hexdigest()
        or not isinstance(manifest.verifier_revision, str)
        or not manifest.verifier_revision.strip()
    ):
        raise ValueError("invalid manifest source binding")
    if len(manifest.tables) > 2000:
        raise ValueError("table manifest count exceeds budget")
    validate_tables(text, manifest.tables, text_revision=manifest.text_revision)
    body = dict(revision=REVISION, **asdict(manifest))
    raw = json.dumps(
        body, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()
    if len(raw) > MAX_BYTES:
        raise ValueError("table manifest exceeds storage budget")
    return json.loads(raw), hashlib.sha256(raw).hexdigest()


def restore_manifest(
    text: str,
    body: dict,
    digest: str,
    *,
    pdf_digest: str,
    text_revision: str,
    verifier_revision: str,
) -> TableManifest:
    """Revalidate every range and binding, even if stored JSON has a valid hash."""
    try:
        if (
            len(
                json.dumps(
                    body, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
                ).encode()
            )
            > MAX_BYTES
        ):
            raise ValueError("table manifest exceeds storage budget")
        if set(body) != {
            "revision",
            "pdf_digest",
            "text_digest",
            "text_revision",
            "verifier_revision",
            "tables",
        }:
            raise ValueError("invalid manifest fields")
        if (
            body["revision"] != REVISION
            or body["pdf_digest"] != pdf_digest
            or body["text_revision"] != text_revision
            or body["verifier_revision"] != verifier_revision
            or type(body["tables"]) is not list
            or len(body["tables"]) > 2000
        ):
            raise ValueError("stale manifest binding")
        tables = []
        for value in body["tables"]:
            data = dict(value)
            data["regions"] = tuple(TableRegion(**r) for r in data["regions"])
            data["notes"] = tuple(TableNoteReference(**n) for n in data["notes"])
            grid = data["grid"]
            if grid is not None:
                data["grid"] = TableGrid(
                    **{
                        **grid,
                        "row_ids": tuple(grid["row_ids"]),
                        "cells": tuple(CellSpan(**c) for c in grid["cells"]),
                        "headers": tuple(HeaderScope(**h) for h in grid["headers"]),
                        "blank_slots": tuple(tuple(slot) for slot in grid["blank_slots"]),
                    }
                )
            tables.append(TableBlock(**data))
        result = TableManifest(
            pdf_digest, body["text_digest"], text_revision, verifier_revision, tuple(tables)
        )
        canonical, actual = freeze_manifest(text, result)
        if canonical != body or actual != digest:
            raise ValueError("table manifest integrity mismatch")
        return result
    except (TypeError, KeyError, AttributeError, OverflowError) as exc:
        raise ValueError("invalid table manifest") from exc
