"""Read-time equivalence for neutral associations on the same verified source occurrences."""

from collections import defaultdict
from dataclasses import replace


def association_key(edge, kinds):
    if not edge.undirected or not edge.text_supported or len(edge.support_ranges) != 1:
        return None
    support = edge.support_ranges[0]
    revision = support["text_revision_id"]
    start, end = support["start_offset"], support["end_offset"]
    mentions = edge.endpoint_mentions
    if len(mentions) != 2 or {m["endpoint"] for m in mentions} != {"source", "target"}:
        return None
    locations = []
    for m in mentions:
        node = edge.source if m["endpoint"] == "source" else edge.target
        if (
            m["entity_id"] != node
            or m["text_revision_id"] != revision
            or m["chunk_id"] != support["chunk_id"]
            or not start <= m["start_offset"] < m["end_offset"] <= end
        ):
            return None
        locations.append((m["start_offset"], m["end_offset"], m["quote"], kinds[node]))
    if locations[0] == locations[1]:
        return None
    return revision, start, end, tuple(sorted(locations))


def project_edges(edges, kinds):
    """Scope/ownership/labels must be checked by the reader before projecting a single view."""
    groups = defaultdict(list)
    projected = []
    for edge in edges:
        key = association_key(edge, kinds)
        if key is None:
            projected.append(edge)
        else:
            groups[key].append(edge)
    for members in groups.values():
        chunks = {edge.support_ranges[0]["chunk_id"] for edge in members}
        if len(members) == 1 or len(chunks) != len(members):
            projected.extend(members)
            continue
        members.sort(key=lambda edge: edge.id)
        projected.append(
            replace(
                members[0],
                members=tuple(members),
                support_chunk_ids=tuple(sorted(chunks)),
                support_ranges=tuple(r for member in members for r in member.support_ranges),
            )
        )
    return tuple(sorted(projected, key=lambda edge: edge.id))
