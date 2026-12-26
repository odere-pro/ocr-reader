import ast
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.req("REQ-28")

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
PATTERNS_DOC = DOCS / "patterns.md"
ENFORCED_ADRS = ("0002", "0003", "0004", "0013", "0014", "0015", "0016")
PATTERN_HEADER = "| Pattern | Why | Code | Decision | Gate |"
ENFORCEMENT_HEADER = "| Rule | Gate | Fails when |"
MIN_PATTERNS = 9
CODE_REF = re.compile(r"`([\w.-]+/[\w./-]+\.(?:py|toml|md)|[\w.-]+\.toml)(?:::([\w.]+))?`")
FOLDER_REF = re.compile(r"`((?:src|tests)/[\w/]+/)`")
LINK_REF = re.compile(r"\]\(([\w./-]+\.md)\)")
MAKE_REF = re.compile(r"`make ([\w-]+(?: [\w-]+)?)`")


def _top_names(tree: ast.Module) -> dict[str, ast.AST]:
    names: dict[str, ast.AST] = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            names[node.name] = node
        targets = (
            node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
        )
        names.update({t.id: node for t in targets if isinstance(t, ast.Name)})
    return names


def _has_name(path: Path, dotted: str) -> bool:
    head, *rest = dotted.split(".")
    node = _top_names(ast.parse(path.read_text(encoding="utf-8"))).get(head)
    if node is None or not rest:
        return node is not None
    members = node.body if isinstance(node, ast.ClassDef) else []
    return any(getattr(m, "name", None) == rest[0] for m in members)


def _make_targets(root: Path) -> set[str]:
    files = [root / "Makefile", *sorted((root / "mk").glob("*.mk"))]
    text = "\n".join(f.read_text(encoding="utf-8") for f in files if f.is_file())
    return {name.replace(".", " ") for name in re.findall(r"^([\w.-]+):", text, re.MULTILINE)}


def broken_refs(text: str, root: Path, doc_dir: Path) -> list[str]:
    broken = [f for f in FOLDER_REF.findall(text) if not (root / f).is_dir()]
    broken += [link for link in LINK_REF.findall(text) if not (doc_dir / link).is_file()]
    targets = _make_targets(root)
    broken += [f"make {t}" for t in MAKE_REF.findall(text) if t not in targets]
    for path, name in CODE_REF.findall(text):
        found = root / path
        if not found.is_file():
            broken.append(path)
        elif name and not _has_name(found, name):
            broken.append(f"{path}::{name}")
    return broken


def section(text: str, heading: str) -> str:
    start = text.index(f"\n## {heading}\n")
    end = text.find("\n## ", start + 1)
    return text[start : end if end > 0 else len(text)]


def table_rows(text: str) -> list[list[str]]:
    lines = [line for line in text.splitlines() if line.startswith("| ")]
    return [[c.strip() for c in line.strip("|").split(" | ")] for line in lines[1:]]


def _adr(number: str) -> Path:
    return next((DOCS / "adr").glob(f"{number}-*.md"))


def test_each_code_reference_of_the_patterns_doc_exists() -> None:
    text = PATTERNS_DOC.read_text(encoding="utf-8")
    assert len(CODE_REF.findall(text)) >= 2 * MIN_PATTERNS
    assert broken_refs(text, ROOT, PATTERNS_DOC.parent) == []


def test_each_pattern_has_why_code_decision_and_gate() -> None:
    part = section(PATTERNS_DOC.read_text(encoding="utf-8"), "Pattern map")
    header = next(line for line in part.splitlines() if line.startswith("| Pattern |"))
    assert header == PATTERN_HEADER
    rows = table_rows(part)
    assert len(rows) >= MIN_PATTERNS
    assert [row[0] for row in rows if len(row) != 5 or len(row[1].split()) < 6] == []
    assert [row[0] for row in rows if not CODE_REF.search(row[2]) or not LINK_REF.search(row[3])] == []
    assert [row[0] for row in rows if not CODE_REF.search(row[4]) and not MAKE_REF.search(row[4])] == []


@pytest.mark.parametrize("number", ENFORCED_ADRS)
def test_each_gate_of_an_adr_enforcement_table_exists(number: str) -> None:
    path = _adr(number)
    part = section(path.read_text(encoding="utf-8"), "Enforcement")
    assert ENFORCEMENT_HEADER in part.splitlines()
    rows = table_rows(part)
    assert rows
    assert [row[0] for row in rows if not CODE_REF.search(row[1]) and not MAKE_REF.search(row[1])] == []
    assert broken_refs(part, ROOT, path.parent) == []


def test_the_reference_gate_finds_each_broken_form(tmp_path: Path) -> None:
    (tmp_path / "src" / "a").mkdir(parents=True)
    (tmp_path / "src" / "a" / "m.py").write_text("class K:\n    def run(self): ...\nX = 1\n", encoding="utf-8")
    (tmp_path / "Makefile").write_text("check: test\n", encoding="utf-8")
    (tmp_path / "ok.md").write_text("# ok\n", encoding="utf-8")
    text = (
        "`src/a/m.py::K.run` `src/a/m.py::X` `src/a/` [ok](ok.md) `make check` "
        "`src/a/m.py::K.gone` `src/a/m.py::Y` `src/a/none.py` `src/b/` [gone](gone.md) `make gone` `none.toml`"
    )
    assert broken_refs(text, tmp_path, tmp_path) == [
        "src/b/",
        "gone.md",
        "make gone",
        "src/a/m.py::K.gone",
        "src/a/m.py::Y",
        "src/a/none.py",
        "none.toml",
    ]
