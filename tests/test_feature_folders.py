import re
import tomllib
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent.parent
MAX_FOLDERS_WITHOUT_DOCS = 0
FOLDER_FILES = ("AGENTS.md", "TODO.md")
NOT_FEATURES = ("tests", "__pycache__")


def structure() -> dict[str, Any]:
    return tomllib.loads((ROOT / "devkit.toml").read_text(encoding="utf-8"))["structure"]


def feature_folders() -> list[Path]:
    roots = [ROOT / str(r) for r in structure()["roots"]]
    return sorted(
        p
        for r in roots
        for p in r.iterdir()
        if p.is_dir() and not p.name.startswith(("_", ".")) and p.name not in NOT_FEATURES
    )


def missing_parts(folder: Path) -> list[str]:
    out = [name for name in FOLDER_FILES if not (folder / name).is_file()]
    if not any(folder.rglob("test_*.py")):
        out.append("test_*.py")
    return out


@pytest.mark.req("REQ-28")
def test_each_feature_folder_has_docs_and_tests() -> None:
    gaps = {f.name: parts for f in feature_folders() if (parts := missing_parts(f))}
    assert len(feature_folders()) >= 31
    assert len(gaps) <= MAX_FOLDERS_WITHOUT_DOCS, gaps


@pytest.mark.req("REQ-28")
def test_structure_keys_name_every_feature_root() -> None:
    assert structure() == {
        "roots": ["src/domain", "src/application", "src/application/pipeline", "src/adapters"],
        "fixed": ["src"],
        "tests": "beside",
    }


@pytest.mark.req("REQ-28")
def test_make_check_runs_the_structure_lint() -> None:
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    check = re.search(r"^check:(.*)$", makefile, re.M)
    assert check is not None
    assert "lint-structure" in check.group(1).split()


@pytest.mark.req("REQ-28")
def test_missing_todo_is_found(tmp_path: Path) -> None:
    folder = tmp_path / "feature"
    (folder / "tests").mkdir(parents=True)
    (folder / "AGENTS.md").write_text("# feature\n", encoding="utf-8")
    (folder / "tests" / "test_x.py").write_text("", encoding="utf-8")
    assert missing_parts(folder) == ["TODO.md"]
    (folder / "tests" / "test_x.py").unlink()
    (folder / "TODO.md").write_text("# TODO: feature\n", encoding="utf-8")
    assert missing_parts(folder) == ["test_*.py"]


@pytest.mark.req("REQ-28")
def test_wheel_and_coverage_leave_out_feature_tests() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    tool = project["tool"]
    assert "src/**/tests" in tool["hatch"]["build"]["targets"]["wheel"]["exclude"]
    assert "src/**/tests/*" in tool["coverage"]["run"]["omit"]
