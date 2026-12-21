from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from select_tests import select

ROOT = Path(__file__).resolve().parents[4]
SCRIPT = Path(__file__).resolve().parent / "select_tests.py"

TREE = {
    "src/domain/kernel/values/money.py": "X = 1\n",
    "src/domain/kernel/values/tests/test_money.py": "from domain.kernel.values.money import X\n",
    "src/adapters/api/app.py": "from domain.kernel.values import money\n",
    "src/adapters/api/tests/test_app.py": "import adapters.api.app\n",
    "src/wiring.py": "W = 1\n",
    "tests/test_wiring.py": "from wiring import W\n",
    "tests/test_other.py": "import json\n",
    ".claude/skills/ocr-map/scripts/map.py": "M = 1\n",
    ".claude/skills/ocr-map/scripts/map_test.py": "import map\n",
}


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    for name, text in TREE.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
    return tmp_path


@pytest.mark.req("REQ-28")
def test_a_changed_test_file_selects_itself(tree: Path) -> None:
    assert select(tree, ["tests/test_other.py"]) == ["tests/test_other.py"]


@pytest.mark.req("REQ-28")
def test_a_src_module_selects_its_feature_tests_and_each_importer(tree: Path) -> None:
    found = select(tree, ["src/domain/kernel/values/money.py"])
    assert found == ["src/domain/kernel/values/tests"]


@pytest.mark.req("REQ-28")
def test_an_importer_outside_the_feature_folder_is_selected(tree: Path) -> None:
    found = select(tree, ["src/adapters/api/app.py", "src/wiring.py"])
    assert found == ["src/adapters/api/tests", "tests/test_wiring.py"]


@pytest.mark.req("REQ-28")
def test_a_package_import_reaches_the_module(tree: Path) -> None:
    (tree / "tests/test_pkg.py").write_text("from domain.kernel.values import money\n", encoding="utf-8")
    assert "tests/test_pkg.py" in select(tree, ["src/domain/kernel/values/money.py"])


@pytest.mark.req("REQ-28")
def test_a_skill_script_selects_the_tests_beside_it(tree: Path) -> None:
    assert select(tree, [".claude/skills/ocr-map/scripts/map.py"]) == [".claude/skills/ocr-map/scripts/map_test.py"]


@pytest.mark.req("REQ-28")
def test_docs_and_deleted_files_select_nothing(tree: Path) -> None:
    assert select(tree, ["docs/dx.md", "tests/test_gone.py", "Makefile"]) == []


def _git(root: Path, *args: str) -> None:
    quiet = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": ""}
    env = {**os.environ, **quiet, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    subprocess.run(["git", *args], cwd=root, check=True, env=env, capture_output=True)  # noqa: S603, S607


@pytest.mark.req("REQ-28")
def test_cli_prints_one_path_per_line_and_exits_zero(tree: Path) -> None:
    _git(tree, "init", "-q")
    _git(tree, "add", "-A")
    _git(tree, "commit", "-q", "-m", "base")
    (tree / "src/wiring.py").write_text("W = 2\n", encoding="utf-8")
    (tree / "README.md").write_text("changed\n", encoding="utf-8")
    res = subprocess.run(  # noqa: S603
        [sys.executable, str(SCRIPT), "--base", "HEAD", "--kind", "python", "--root", str(tree)],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert res.returncode == 0, res.stderr
    assert res.stdout.splitlines() == ["src/wiring.py"]


@pytest.mark.req("REQ-28")
def test_cli_with_a_bad_base_exits_two() -> None:
    res = subprocess.run(  # noqa: S603
        [sys.executable, str(SCRIPT), "--base", "no-such-ref-x"],
        capture_output=True,
        text=True,
        cwd=ROOT,
        timeout=60,
        check=False,
    )
    assert res.returncode == 2
    assert "select-tests:" in res.stderr
