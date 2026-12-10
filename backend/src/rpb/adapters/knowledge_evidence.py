"""Research registers immutable references; authorized human reads verify pins."""

import hashlib
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from rpb.adapters.knowledge_baseline_papers import content_digest, pinned_revisions
from rpb.adapters.knowledge_build_tables import graph_nodes
from rpb.adapters.knowledge_evidence_tables import evidence
from rpb.adapters.knowledge_paper_tables import (
    material_revisions,
    object_lifecycle,
    objects,
    paper_revisions,
    version_material_pins,
    version_object_pins,
)
from rpb.adapters.knowledge_retention_tables import require_available
from rpb.adapters.knowledge_tables import versions
from rpb.adapters.material_derived_text import PUBLISHED_PAGE_PROOFS
from rpb.modules.account_config.application.ports import AccountError


def register(conn: Any, project: UUID, version: UUID, items: Any) -> None:
    require_available(conn, project, version)
    for item in items:
        ref = item["evidence"]
        if ref["project_id"] != str(project) or ref["knowledge_version_id"] != str(version):
            raise ValueError("reference outside accepted version")
        value = {
            "project_id": project,
            "id": UUID(ref["id"]),
            "knowledge_version_id": version,
            "body": ref,
            "body_digest": content_digest(ref),
            "excerpt_digest": hashlib.sha256(item["excerpt"].encode()).hexdigest(),
        }
        conn.execute(insert(evidence).values(**value).on_conflict_do_nothing())
        stored = (
            conn.execute(
                sa.select(evidence).where(
                    evidence.c.project_id == project, evidence.c.id == value["id"]
                )
            )
            .mappings()
            .one()
        )
        if dict(stored) != value:
            raise ValueError("immutable evidence identity collision")


def version_record(conn: Any, project: UUID, version: UUID) -> Any:
    require_available(conn, project, version)
    row = (
        conn.execute(
            sa.select(versions).where(
                versions.c.project_id == project, versions.c.id == version, versions.c.sealed
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
    if content_digest(row["manifest"]) != row["manifest_digest"]:
        raise AccountError("STORAGE_FILE_UNAVAILABLE", 410)
    return row


def paper(conn: Any, project: UUID, version: UUID, asset: UUID) -> dict[str, Any]:
    record = version_record(conn, project, version)
    member = next(
        (p for p in record["manifest"]["papers"] if p["project_paper_id"] == str(asset)), None
    )
    if member is None:
        raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
    row = (
        conn.execute(
            pinned_revisions(project, version).where(
                # Filtering the pin-bound revision prevents cross-version reconstruction.
                paper_revisions.c.id == UUID(member["paper_revision_id"]),
            )
        )
        .mappings()
        .one_or_none()
    )
    if (
        row is None
        or row["project_paper_id"] != asset
        or content_digest(row["content"]) != row["digest"]
    ):
        raise AccountError("STORAGE_FILE_UNAVAILABLE", 410)
    body = row["content"]
    nodes = conn.scalars(
        sa.select(graph_nodes.c.id).where(
            graph_nodes.c.project_id == project,
            graph_nodes.c.view_id == UUID(record["manifest"]["graph_view_id"]),
            graph_nodes.c.kind == "paper",
            graph_nodes.c.identity_key == str(asset) + ":" + str(row["id"]),
        )
    )
    processing = {
        k: body["processing"].get(k) for k in ("status", "text_source_kind", "failure_reason")
    }
    processing["participates_in_knowledge"] = True
    return {
        "id": str(asset),
        "project_id": str(project),
        "knowledge_version_id": str(version),
        "asset_revision": str(row["id"]),
        "title": body["metadata"]["title"],
        "metadata": body["metadata"],
        "analysis": body["analysis"],
        "screening": body["screening"],
        "processing": processing,
        "document_refs": [member["objects"]["file"]] if member["objects"].get("file") else [],
        "graph_refs": [str(n) for n in nodes],
        "unavailable_reason": None,
    }


def material(
    conn: Any,
    project: UUID,
    version: UUID,
    asset: UUID,
    *,
    record: Any = None,
    include_page_proof: bool = False,
) -> dict[str, Any]:
    if record is None:
        record = version_record(conn, project, version)
    member = next(
        (m for m in record["manifest"].get("materials", []) if m["asset_id"] == str(asset)), None
    )
    if member is None:
        raise AccountError("PERMISSION_RESOURCE_UNAVAILABLE", 404)
    revision = UUID(member["asset_revision"])
    row = (
        conn.execute(
            sa.select(material_revisions.c.content, material_revisions.c.digest)
            .join(
                version_material_pins,
                sa.and_(
                    version_material_pins.c.project_id == material_revisions.c.project_id,
                    version_material_pins.c.material_revision_id == material_revisions.c.id,
                ),
            )
            .where(
                material_revisions.c.project_id == project,
                material_revisions.c.asset_id == asset,
                material_revisions.c.id == revision,
                version_material_pins.c.version_id == version,
            )
        )
        .mappings()
        .one_or_none()
    )
    if (
        not row
        or content_digest(row["content"]) != row["digest"]
        or row["digest"] != member["digest"]
    ):
        raise AccountError("STORAGE_FILE_UNAVAILABLE", 410)
    nodes = conn.scalars(
        sa.select(graph_nodes.c.id).where(
            graph_nodes.c.project_id == project,
            graph_nodes.c.view_id == UUID(record["manifest"]["graph_view_id"]),
            graph_nodes.c.kind == "material",
            graph_nodes.c.identity_key == str(asset) + ":" + str(revision),
        )
    )
    internal = {"analysis_lineage", "notebook_spans", "word_table_layout"}
    if not include_page_proof:
        internal.update(key for key, _ in PUBLISHED_PAGE_PROOFS.values())
    return {
        **{k: v for k, v in row["content"].items() if k not in internal},
        "id": str(asset),
        "project_id": str(project),
        "knowledge_version_id": str(version),
        "asset_revision": str(revision),
        "document_refs": [member["objects"]["file"]],
        "graph_refs": [str(n) for n in nodes],
        "unavailable_reason": None,
    }


def material_source_pages(
    asset: dict[str, Any], locators: Any, text: str, start: int, end: int
) -> dict[str, list[int]]:
    from rpb.adapters.knowledge_object_stage import validated_locators

    digest_key, evidence_key = PUBLISHED_PAGE_PROOFS[asset["content_format"]]
    locations = validated_locators(locators, text, "material_text")
    if (
        not 0 <= start < end <= len(text)
        or asset.get(digest_key) != content_digest(locations)
        or any(loc["page"] is None for loc in locations)
    ):
        raise AccountError("STORAGE_FILE_UNAVAILABLE", 410)
    return {
        evidence_key: sorted(
            {
                loc["page"]
                for loc in locations
                if loc["start_offset"] < end and loc["end_offset"] > start
            }
        )
    }


def resolve(conn: Any, files: Any, project: UUID, version: UUID, identity: UUID) -> dict[str, Any]:
    row = (
        conn.execute(
            sa.select(evidence).where(
                evidence.c.project_id == project,
                evidence.c.knowledge_version_id == version,
                evidence.c.id == identity,
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        from rpb.adapters.knowledge_graph_read import resolve_support

        return resolve_support(conn, files, project, version, identity)
    ref = row["body"]
    try:
        record = version_record(conn, project, version)
        if content_digest(ref) != row["body_digest"] or files is None:
            raise ValueError()
        is_material = ref["asset_kind"] == "material"
        collection, asset_key, revision_key = (
            ("materials", "asset_id", "asset_revision")
            if is_material
            else ("papers", "project_paper_id", "paper_revision_id")
        )
        member = next(
            p
            for p in record["manifest"][collection]
            if p[asset_key] == ref["asset_id"] and p[revision_key] == ref["asset_revision"]
        )
        if is_material and ref.get("document_asset_id") != member["objects"]["file"]:
            raise ValueError("material evidence document differs from pinned original")
        if is_material:
            from rpb.adapters.knowledge_files import read_file

            read_file(
                conn,
                files,
                project,
                version,
                UUID(member["objects"]["file"]),
                UUID(ref["asset_id"]),
                "material",
            )
        text_id = UUID(ref["target"]["text_revision_id"])
        if member["objects"]["text"] != str(text_id):
            raise ValueError()
        obj = (
            conn.execute(
                sa.select(objects, object_lifecycle.c.state.label("lifecycle"))
                .select_from(
                    objects.join(
                        version_object_pins,
                        sa.and_(
                            objects.c.project_id == version_object_pins.c.project_id,
                            objects.c.id == version_object_pins.c.object_id,
                        ),
                    ).join(
                        object_lifecycle,
                        sa.and_(
                            objects.c.project_id == object_lifecycle.c.project_id,
                            objects.c.id == object_lifecycle.c.object_id,
                        ),
                    )
                )
                .where(
                    objects.c.project_id == project,
                    objects.c.id == text_id,
                    objects.c.kind == "text",
                    version_object_pins.c.version_id == version,
                )
            )
            .mappings()
            .one_or_none()
        )
        if (
            obj is None
            or obj["lifecycle"] != "ready"
            or str(obj["material_revision_id" if is_material else "paper_revision_id"])
            != ref["asset_revision"]
            or record["ready_proof"]["object_digests"].get(str(text_id)) != obj["sha256"]
        ):
            raise ValueError()
        text = files.read(project, obj["attempt_id"], text_id, obj["sha256"]).decode("utf-8")
        start, end = ref["locator"]["start_offset"], ref["locator"]["end_offset"]
        if (
            not 0 <= start < end <= len(text)
            or hashlib.sha256(text[start:end].encode()).hexdigest() != row["excerpt_digest"]
        ):
            raise ValueError()
        asset_id = UUID(ref["asset_id"])
        asset = (
            material(conn, project, version, asset_id, record=record, include_page_proof=True)
            if is_material
            else paper(conn, project, version, asset_id)
        )
        if asset["processing"]["text_source_kind"] != ref["text_source_kind"]:
            raise ValueError()
        source_pages = {}
        if is_material and asset["content_format"] in PUBLISHED_PAGE_PROOFS:
            source_pages = material_source_pages(asset, obj["locators"], text, start, end)
    except OSError, ValueError, KeyError, TypeError, StopIteration:
        raise AccountError("STORAGE_FILE_UNAVAILABLE", 410) from None
    return {
        **ref,
        **source_pages,
        **({"excerpt": text[start:end]} if is_material or ref.get("origin_evidence_id") else {}),
        "resolution": {
            "checked_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            "integrity": "verified",
            "risk_notices": [],
        },
    }
