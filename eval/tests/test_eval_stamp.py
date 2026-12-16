from __future__ import annotations

from pathlib import Path

import pytest

from evaltask.stamp import MODELS_FILE, code_hash, hashed_files, stamp_lines
from evaltask.task import ROOT


def _tree(root: Path) -> None:
    files = {
        "src/wiring.py": "from adapters.models import prompts\nimport os\n",
        "src/ocr_reader.py": "import wiring\n",
        "src/adapters/__init__.py": "",
        "src/adapters/models/__init__.py": "",
        "src/adapters/models/prompts.py": "TEXT = 'read'\n",
        "src/adapters/models/table.toml": "a = 1\n",
        "src/adapters/models/tests/test_x.py": "X = 1\n",
        "src/adapters/cli/app.py": "Y = 2\n",
        MODELS_FILE: "models: {}\n",
    }
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")


@pytest.mark.req("REQ-27")
def test_the_hash_covers_the_import_closure_its_data_and_the_models_file(tmp_path: Path) -> None:
    _tree(tmp_path)
    names = [p.relative_to(tmp_path).as_posix() for p in hashed_files(tmp_path)]
    assert names == [
        MODELS_FILE,
        "src/adapters/__init__.py",
        "src/adapters/models/__init__.py",
        "src/adapters/models/prompts.py",
        "src/adapters/models/table.toml",
        "src/ocr_reader.py",
        "src/wiring.py",
    ]


@pytest.mark.req("REQ-27")
def test_a_prompt_change_changes_the_hash_and_a_test_change_does_not(tmp_path: Path) -> None:
    _tree(tmp_path)
    before = code_hash(tmp_path)
    (tmp_path / "src/adapters/models/tests/test_x.py").write_text("X = 2\n", encoding="utf-8")
    (tmp_path / "src/adapters/cli/app.py").write_text("Y = 3\n", encoding="utf-8")
    assert code_hash(tmp_path) == before
    (tmp_path / "src/adapters/models/prompts.py").write_text("TEXT = 'write'\n", encoding="utf-8")
    assert code_hash(tmp_path) != before


@pytest.mark.req("REQ-27")
def test_the_real_tree_hashes_the_prompts_the_recipes_and_the_routes() -> None:
    names = {p.relative_to(ROOT).as_posix() for p in hashed_files(ROOT)}
    assert {"src/wiring.py", "src/adapters/models/prompts.py", "src/adapters/banks/registry.toml", MODELS_FILE} <= names
    assert any(n.startswith("src/adapters/recipes/builtin/") for n in names)
    assert not any("/tests/" in n for n in names)
    assert len(code_hash(ROOT)) == 64


@pytest.mark.req("REQ-27")
def test_the_stamp_lines_name_the_commit_and_the_hash(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _tree(tmp_path)
    monkeypatch.setenv("EVAL_COMMIT", "abc1234")
    assert stamp_lines(tmp_path) == ["Commit: abc1234.", f"Code hash: {code_hash(tmp_path)}."]
    monkeypatch.delenv("EVAL_COMMIT")
    assert stamp_lines(tmp_path)[0] == "Commit: unknown."
