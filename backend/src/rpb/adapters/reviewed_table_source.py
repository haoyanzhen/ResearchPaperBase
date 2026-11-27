"""Explicitly installed reviewed-source capability for fixed corpus evaluations.

Not an upload API or automatic detector. The host pins the reviewed bundle hash;
request data, model output and stored 'verified' flags cannot install a bundle.
Unknown PDF/text combinations remain unresolved. General PDF verification stays
with the sandboxed parser and must not inherit this corpus-specific trust.
"""

import hashlib
import json
from dataclasses import replace

from rpb.modules.knowledge.domain.table_manifest import TableManifest, restore_manifest


class ReviewedTableSource:
    def __init__(self, raw: bytes, *, expected_digest: str):
        if len(raw) > 8_000_000 or hashlib.sha256(raw).hexdigest() != expected_digest:
            raise ValueError("reviewed source bundle integrity mismatch")

        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError("duplicate reviewed source field")
                result[key] = value
            return result

        bundle = json.loads(raw, object_pairs_hook=unique)
        if (
            set(bundle) != {"revision", "documents"}
            or bundle["revision"] != "reviewed-corpus-tables-v1"
        ):
            raise ValueError("unsupported reviewed source bundle")
        if type(bundle["documents"]) is not list or len(bundle["documents"]) > 2000:
            raise ValueError("invalid reviewed document inventory")
        self.revision = "reviewed-corpus:" + expected_digest
        self._documents = {}
        for entry in bundle["documents"]:
            if set(entry) != {"manifest", "digest"}:
                raise ValueError("invalid reviewed source record")
            body = entry["manifest"]
            key = body["pdf_digest"], body["text_digest"]
            if key in self._documents:
                raise ValueError("duplicate reviewed document")
            self._documents[key] = entry

    def resolve(self, raw: bytes, text: str, *, text_revision: str) -> TableManifest | None:
        key = hashlib.sha256(raw).hexdigest(), hashlib.sha256(text.encode()).hexdigest()
        entry = self._documents.get(key)
        if entry is None:
            return None
        body = entry["manifest"]
        original = restore_manifest(
            text,
            body,
            entry["digest"],
            pdf_digest=key[0],
            text_revision=body["text_revision"],
            verifier_revision=body["verifier_revision"],
        )
        tables = tuple(
            replace(
                t,
                text_revision=text_revision,
                notes=tuple(replace(n, text_revision=text_revision) for n in t.notes),
            )
            for t in original.tables
        )
        return TableManifest(key[0], key[1], text_revision, self.revision, tables)
