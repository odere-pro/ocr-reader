from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from application.ports.settings import DEFAULT_MODEL
from tests.model_list import load

MODELS = Path(__file__).resolve().parent.parent / "docs" / "compliance" / "models.yaml"
EVAL_MODEL = "openrouter/qwen2.5-vl-72b"


@pytest.mark.req("REQ-27")
def test_the_model_list_names_the_one_default_model_on_loopback():
    data = load(MODELS)
    app = [m for m in data["models"].values() if data["routes"][m["route"]]["use"] == "app"]
    assert [(m["route"], m["id"]) for m in app] == [("ollama", DEFAULT_MODEL)]


@pytest.mark.req("REQ-27")
def test_the_eval_route_names_its_key_variable_and_keeps_no_data():
    route = load(MODELS)["routes"]["openrouter"]
    assert route["use"] == "eval"
    assert route["key_env"] == "ROUTER_API_KEY"
    assert route["provider"] == {"data_collection": "deny", "zdr": True}


@pytest.mark.req("REQ-27")
def test_each_model_has_a_digest_slot_and_a_price():
    models = load(MODELS)["models"].values()
    assert all(m["digest"] is None or re.fullmatch("[0-9a-f]{64}", m["digest"]) for m in models)
    assert all("source" in m["price"] for m in models)


def _set(data: dict, change: str) -> None:
    routes, models, read = data["routes"], data["models"], data["roles"]["read"]
    edits = {
        "model": lambda: models["local/qwen"].update(id="other:7b"),
        "route": lambda: routes["ollama"].update(base_url="http://model-box:11434"),
        "role": lambda: read.update(uses=["vision"]),
        "primary": lambda: read.update(primary="local/missing"),
        "use": lambda: routes["ollama"].pop("use"),
        "eval_as_app": lambda: routes["openrouter"].update(use="app"),
        "eval_key": lambda: routes["openrouter"].pop("key_env"),
        "eval_key_value": lambda: routes["openrouter"].update(key_env="router key"),
        "eval_key_inline": lambda: routes["openrouter"].update(api_key="ROUTER_API_KEY"),
        "eval_zdr": lambda: routes["openrouter"]["provider"].update(zdr=False),
        "eval_collect": lambda: routes["openrouter"]["provider"].update(data_collection="allow"),
        "default_on_eval": lambda: read.update(primary=EVAL_MODEL),
        "digest": lambda: models["local/qwen"].pop("digest"),
        "price": lambda: models[EVAL_MODEL].pop("price"),
    }
    edits[change]()


def _drifted(tmp_path: Path, change: str) -> Path:
    data = yaml.safe_load(MODELS.read_text(encoding="utf-8"))
    _set(data, change)
    path = tmp_path / "models.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


@pytest.mark.req("REQ-27")
@pytest.mark.parametrize(
    ("change", "message"),
    [
        ("model", "code default"),
        ("route", "loopback"),
        ("role", "every model call role"),
        ("primary", "primary model"),
        ("use", "use: app or use: eval"),
        ("eval_as_app", "loopback"),
        ("eval_key", "key_env"),
        ("eval_key_value", "key_env"),
        ("eval_key_inline", "only names the key variable"),
        ("eval_zdr", "zdr: true"),
        ("eval_collect", "data_collection: deny"),
        ("default_on_eval", "app default"),
        ("digest", "digest and price"),
        ("price", "digest and price"),
    ],
)
def test_a_model_list_that_drifts_from_the_code_is_refused(tmp_path: Path, change: str, message: str):
    with pytest.raises(ValueError, match=message):
        load(_drifted(tmp_path, change))
