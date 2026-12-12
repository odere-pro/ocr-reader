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


def _drifted(tmp_path: Path, change: str) -> Path:
    data = yaml.safe_load(MODELS.read_text(encoding="utf-8"))
    route = data["routes"]["ollama"]
    if change == "model":
        data["models"]["local/qwen"]["id"] = "other:7b"
    elif change == "route":
        route["base_url"] = route["base_url"].replace("127.0.0.1", "model-box")
    elif change == "role":
        data["roles"]["read"]["uses"] = ["vision"]
    else:
        data["roles"]["read"]["primary"] = "local/missing"
    path = tmp_path / "models.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


@pytest.mark.req("REQ-27")
@pytest.mark.parametrize(
    ("change", "message"),
    [("model", "code default"), ("route", "loopback"), ("role", "every model call role"), ("primary", "primary model")],
)
def test_a_model_list_that_drifts_from_the_code_is_refused(tmp_path: Path, change: str, message: str):
    with pytest.raises(ValueError, match=message):
        load(_drifted(tmp_path, change))
