"""Shared seal/read checks for relation-local mentions stored as owned graph labels."""

from uuid import UUID

NATIVE_REVISIONS = {"entity-mentions-v1", "entity-mentions-v2"}


def storage_revision(report):
    revision = report.get("validation_revision", report.get("revision"))
    return (
        "entity-mentions-v2"
        if revision in {"entity-mentions-v2", "entity-mentions-structures-v2"}
        else "entity-mentions-v1"
    )


def check_endpoint_mentions(edge, labels, supports):
    binding = edge.get("endpoint_mentions")
    if binding is None:
        if edge["extractor_revision"] in NATIVE_REVISIONS:
            raise ValueError("missing mention binding")
        return
    if not isinstance(binding, dict) or set(binding) != {"source", "target"}:
        raise ValueError("invalid mention binding")
    if edge["extractor_revision"] not in NATIVE_REVISIONS or binding["target"] is None:
        raise ValueError("invalid mention revision")
    for side in ("source", "target"):
        value = binding[side]
        if value is None:
            if side != "source":
                raise ValueError("missing endpoint mention")
            continue
        label = labels[UUID(value)]
        if label["node_id"] != edge[side + "_id"] or label["source"]["kind"] != "text":
            raise ValueError("wrong mention owner")
        m = label["source"]
        if not any(
            s["kind"] == "text"
            and str(s["chunk_id"]) == str(m["chunk_id"])
            and str(s["text_revision_id"]) == str(m["text_revision_id"])
            and s["start_offset"] <= m["start_offset"] < m["end_offset"] <= s["end_offset"]
            for s in supports
        ):
            raise ValueError("mention outside relation evidence")


def check_mention_projection(chunk, extraction, checked, nodes, labels, edges, supports):
    """Seal actual stored bindings against replay, not just against well-formed spans."""
    from collections import Counter

    from rpb.adapters.knowledge_baseline_papers import content_digest

    expected_revision = storage_revision(checked.report)
    if extraction.get("extractor_revision", expected_revision) != expected_revision:
        raise ValueError("extraction revision differs from replay")
    cid = chunk["id"]
    offset = chunk["start_offset"]
    lookup = {n["identity_key"]: n for n in nodes.values()}
    entity_nodes = {}
    for e in checked.entities:
        key = "mention-entity:" + content_digest([str(cid), extraction["result_digest"], e.id])
        n = lookup[key]
        if n["kind"] != e.kind:
            raise ValueError("entity kind differs from replay")
        entity_nodes[e.id] = n["id"]
    mention_labels = {}
    for m in checked.mentions:
        found = [
            label_row
            for label_row in labels.values()
            if label_row["node_id"] == entity_nodes[m.entity_id]
            and label_row["source"].get("mention_local_id") == m.id
            and str(label_row["source"].get("chunk_id")) == str(cid)
        ]
        if len(found) != 1:
            raise ValueError("missing or duplicated mention label")
        label = found[0]
        source = label["source"]
        entity = next(e for e in checked.entities if e.id == m.entity_id)
        if (
            label["label"] != entity.label
            or source["start_offset"] != offset + m.start
            or source["end_offset"] != offset + m.end
        ):
            raise ValueError("mention differs from replay")
        mention_labels[m.id] = str(label["id"])
    owned = {
        label_row["id"]
        for label_row in labels.values()
        if label_row["node_id"] in entity_nodes.values()
    }
    if owned != {UUID(v) for v in mention_labels.values()}:
        raise ValueError("unexpected entity label")
    paper = lookup[f"{chunk['asset_id']}:{chunk['asset_revision']}"]["id"]
    chunk_node = lookup[str(cid)]["id"]
    expected = Counter(
        (
            paper
            if c.source == "asset"
            else chunk_node
            if c.source == "chunk"
            else entity_nodes[c.source],
            entity_nodes[c.target],
            c.predicate,
            mention_labels[c.source_mention] if c.source_mention else None,
            mention_labels[c.target_mention],
            offset + c.start,
            offset + c.end,
        )
        for c in checked.claims
    )
    actual = Counter()
    for edge in edges:
        if edge["extractor_revision"] not in NATIVE_REVISIONS:
            continue
        ss = [s for s in supports if s["edge_id"] == edge["id"]]
        if not any(s["chunk_id"] == cid for s in ss):
            continue
        if edge["extractor_revision"] != expected_revision:
            raise ValueError("edge revision differs from replay")
        if len(ss) != 1 or ss[0]["kind"] != "text":
            raise ValueError("unexpected mention claim supports")
        s = ss[0]
        b = edge["endpoint_mentions"]
        actual[
            (
                edge["source_id"],
                edge["target_id"],
                edge["predicate"],
                b["source"],
                b["target"],
                s["start_offset"],
                s["end_offset"],
            )
        ] += 1
    if actual != expected:
        raise ValueError("stored mention claims differ from replay")
    return set(entity_nodes.values())


def endpoint_evidence(edge, labels):
    """Public endpoint locations only after version/permission/owner checks."""
    binding = edge.get("endpoint_mentions")
    if binding is None:
        return []
    result = []
    for side in ("source", "target"):
        if binding[side] is None:
            continue
        label = labels[UUID(binding[side])]
        s = label["source"]
        result.append(
            dict(
                endpoint=side,
                entity_id=str(label["node_id"]),
                mention_id=str(label["id"]),
                identity_status="model_asserted_local",
                chunk_id=str(s["chunk_id"]),
                text_revision_id=str(s["text_revision_id"]),
                start_offset=s["start_offset"],
                end_offset=s["end_offset"],
                quote=label["label"],
            )
        )
    return result


def check_native_membership(profile, expected, nodes, edges):
    native_profile = (
        isinstance(profile, dict)
        and profile.get("extractor_entity_mentions_revision") in NATIVE_REVISIONS
    )
    if expected or native_profile:
        actual = {n["id"] for n in nodes if n["identity_key"].startswith("mention-entity:")}
        if actual != expected:
            raise ValueError("unexpected mention identity")
        if any(
            (e["source_id"] in expected or e["target_id"] in expected)
            and e["extractor_revision"] not in NATIVE_REVISIONS
            for e in edges
        ):
            raise ValueError("unaudited relation to mention entity")
    if any(
        e["extractor_revision"] in NATIVE_REVISIONS and e["target_id"] not in expected
        for e in edges
    ):
        raise ValueError("native edge lacks extraction replay")
