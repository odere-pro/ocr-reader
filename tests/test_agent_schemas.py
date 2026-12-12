from __future__ import annotations

from typing import Any

import pytest

from application.agents import BANK_SCHEMA, recipe_schema


def _objects(node: Any, path: str = "$") -> list[tuple[str, dict[str, Any]]]:
    found: list[tuple[str, dict[str, Any]]] = []
    if isinstance(node, dict):
        if node.get("type") == "object" or "properties" in node:
            found.append((path, node))
        for key, value in node.items():
            found.extend(_objects(value, f"{path}.{key}"))
    elif isinstance(node, list):
        for i, value in enumerate(node):
            found.extend(_objects(value, f"{path}[{i}]"))
    return found


@pytest.mark.req("REQ-25")
def test_bank_schema_objects_forbid_additional_properties() -> None:
    objs = _objects(BANK_SCHEMA)
    assert objs
    for path, obj in objs:
        assert obj.get("additionalProperties") is False, path


@pytest.mark.req("REQ-25")
def test_recipe_schema_objects_forbid_additional_properties() -> None:
    """The two objects are the root and `date_formats`."""
    objs = _objects(recipe_schema(3))
    assert len(objs) >= 2
    for path, obj in objs:
        assert obj.get("additionalProperties") is False, path
