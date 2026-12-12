"""Agent hooks: the kit `house-rules` plugin runs the ruff fix and the Stop check, and no local copy is left."""

import json
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.req("REQ-31")
def test_devkit_turns_on_the_kit_ruff_fix_and_stop_check() -> None:
    hooks = tomllib.loads((ROOT / "devkit.toml").read_text(encoding="utf-8"))["hooks"]
    assert hooks == {"python_fix": True, "stop_check": True}


@pytest.mark.req("REQ-31")
def test_settings_enable_the_kit_plugin_and_register_no_local_hook() -> None:
    settings = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert settings["enabledPlugins"]["house-rules@agentic-dev-kit"] is True
    assert "hooks" not in settings
    assert not (ROOT / ".claude" / "hooks").exists()
