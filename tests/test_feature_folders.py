import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
ADAPTERS = ROOT / "src" / "adapters"
MAX_FOLDERS_WITHOUT_DOCS = 0
FOLDER_FILES = ("AGENTS.md", "TODO.md")


def feature_folders() -> list[Path]:
    return sorted(p for p in ADAPTERS.iterdir() if p.is_dir() and not p.name.startswith(("_", ".")))


def missing_parts(folder: Path) -> list[str]:
    out = [name for name in FOLDER_FILES if not (folder / name).is_file()]
    if not any((folder / "tests").glob("test_*.py")):
        out.append("tests/test_*.py")
    return out


@pytest.mark.req("REQ-28")
def test_each_feature_folder_has_docs_and_tests() -> None:
    gaps = {f.name: parts for f in feature_folders() if (parts := missing_parts(f))}
    assert len(gaps) <= MAX_FOLDERS_WITHOUT_DOCS, gaps


@pytest.mark.req("REQ-28")
def test_structure_keys_name_the_adapters_root() -> None:
    table = tomllib.loads((ROOT / "devkit.toml").read_text(encoding="utf-8"))["structure"]
    assert table == {"roots": ["src/adapters"], "fixed": ["src", "src/domain", "src/application"], "tests": "folder"}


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


@pytest.mark.req("REQ-28")
def test_wheel_and_coverage_leave_out_feature_tests() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    tool = project["tool"]
    assert "src/adapters/*/tests" in tool["hatch"]["build"]["targets"]["wheel"]["exclude"]
    assert "src/adapters/*/tests/*" in tool["coverage"]["run"]["omit"]
