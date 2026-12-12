"""The model list in docs/compliance/models.yaml matches the code: one local model on loopback."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from tests.model_list import load

MODELS = Path(__file__).resolve().parent.parent / "docs" / "compliance" / "models.yaml"


@pytest.mark.req("REQ-27")
def test_the_model_list_names_the_one_default_model_on_loopback():
    data = load(MODELS)
    assert [m["route"] for m in data["models"].values()] == ["ollama"]


@pytest.mark.req("REQ-27")
def test_a_model_list_with_another_model_is_refused(tmp_path: Path):
    data = yaml.safe_load(MODELS.read_text(encoding="utf-8"))
    data["models"]["local/qwen"]["id"] = "other:7b"
    drifted = tmp_path / "models.yaml"
    drifted.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(ValueError, match="code default"):
        load(drifted)
