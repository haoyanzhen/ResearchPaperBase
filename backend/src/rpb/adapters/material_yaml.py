"""Validate YAML events while keeping the original source as the only text artifact."""

import yaml
from yaml.events import (
    AliasEvent,
    CollectionEndEvent,
    CollectionStartEvent,
    DocumentStartEvent,
    MappingStartEvent,
    ScalarEvent,
    SequenceStartEvent,
)
from yaml.reader import ReaderError

from rpb.modules.construction.domain.material_table import is_delimited_table

MAX_YAML_DEPTH = 128
MAX_YAML_NODES = 50_000
_TAG_PREFIX = "tag:yaml.org,2002:"
_SCALAR_TAGS = {"binary", "bool", "float", "int", "merge", "null", "str", "timestamp", "value"}


class YamlNoContent(ValueError):
    """The stream contains no YAML content to prepare."""


class YamlTableDisguise(ValueError):
    """The file looks like a delimited table."""


def validate_yaml_structure(text: str) -> None:
    # Parsing events neither constructs objects nor resolves or expands aliases.
    anchors: dict[str, int | None] = {}
    collections: list[tuple[str | None, int]] = []
    expanded_nodes = 0
    documents = 0
    has_content = False
    bare_scalar = False
    try:
        for event in yaml.parse(text, Loader=yaml.SafeLoader):
            if isinstance(event, DocumentStartEvent):
                documents += 1
                anchors.clear()
            elif isinstance(event, CollectionEndEvent):
                anchor, start = collections.pop()
                if anchor is not None:
                    anchors[anchor] = expanded_nodes - start
            elif isinstance(event, AliasEvent):
                size = anchors.get(event.anchor) if event.anchor is not None else None
                if size is None:
                    raise ValueError("YAML alias has no completed anchor")
                expanded_nodes += size
            elif isinstance(event, ScalarEvent | CollectionStartEvent):
                tag = event.tag
                if isinstance(event, ScalarEvent):
                    allowed = _SCALAR_TAGS
                    if not collections:
                        has_content |= bool(event.value or event.style or tag)
                        bare_scalar = event.style is None and tag is None and event.anchor is None
                elif isinstance(event, MappingStartEvent):
                    allowed = {"map", "set"}
                elif isinstance(event, SequenceStartEvent):
                    allowed = {"seq", "omap", "pairs"}
                else:
                    raise ValueError("invalid YAML collection")
                if (
                    tag is not None
                    and tag != "!"
                    and (
                        not tag.startswith(_TAG_PREFIX)
                        or tag.removeprefix(_TAG_PREFIX) not in allowed
                    )
                ):
                    raise ValueError("unsupported YAML tag")
                if event.anchor is not None:
                    if event.anchor in anchors:
                        raise ValueError("duplicate YAML anchor")
                    anchors[event.anchor] = 1 if isinstance(event, ScalarEvent) else None
                if isinstance(event, CollectionStartEvent):
                    has_content = True
                    if len(collections) >= MAX_YAML_DEPTH:
                        raise ValueError("YAML nesting exceeds parsing limits")
                    collections.append((event.anchor, expanded_nodes))
                expanded_nodes += 1
            if expanded_nodes > MAX_YAML_NODES:
                raise ValueError("YAML node count exceeds parsing limits")
    except ReaderError:
        raise ValueError("invalid YAML text") from None
    except yaml.YAMLError:
        if is_delimited_table(text):
            raise YamlTableDisguise from None
        raise ValueError("invalid YAML syntax") from None
    if documents == 1 and bare_scalar and is_delimited_table(text):
        raise YamlTableDisguise
    if not has_content:
        raise YamlNoContent
