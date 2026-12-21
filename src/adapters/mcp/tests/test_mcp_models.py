from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

pytest.importorskip("mcp")

from adapters.mcp import resources
from adapters.mcp.server import create_server

from .test_mcp import as_service, make_service, read

ROOT = Path(__file__).resolve().parents[4]
RECORD = ROOT / "docs" / "compliance" / "models.yaml"
FIELDS = {"name", "route", "use", "host", "id", "digest_set"}


def listed() -> dict[str, dict[str, object]]:
    body = read(create_server(as_service(make_service()), allowed_roots=[]), "ocr-reader://models")
    return {row["name"]: row for row in body["models"]}


@pytest.mark.req("REQ-18")
def test_models_resource_lists_each_recorded_route() -> None:
    record = yaml.safe_load(RECORD.read_text(encoding="utf-8"))
    rows = listed()
    assert set(rows) == set(record["models"])
    assert all(set(row) == FIELDS for row in rows.values())
    local = rows["local/qwen"]
    assert (local["use"], local["host"], local["digest_set"]) == ("app", "127.0.0.1", True)
    assert local["id"] == record["models"]["local/qwen"]["id"]
    assert {row["digest_set"] for name, row in rows.items() if name != "local/qwen"} == {False}


@pytest.mark.req("REQ-18")
def test_models_resource_holds_no_url_and_no_key() -> None:
    text = json.dumps(listed())
    assert "http" not in text
    assert "key" not in text.lower()
    assert "/api/" not in text


@pytest.mark.req("REQ-18")
def test_models_resource_without_a_record_is_empty(tmp_path: Path) -> None:
    assert json.loads(resources.models_json(tmp_path / "none.yaml")) == {"models": []}
