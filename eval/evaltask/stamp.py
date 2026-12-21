from __future__ import annotations

import ast
import hashlib
import os
from pathlib import Path

ROOT_MODULES = ("wiring", "ocr_reader")
SKIP_PARTS = frozenset({"tests", "__pycache__"})
DATA_SUFFIXES = frozenset({".toml", ".json"})
MODELS_FILE = "docs/compliance/models.yaml"


def _module_file(src: Path, name: str) -> Path | None:
    base = src.joinpath(*name.split("."))
    for path in (base.with_suffix(".py"), base / "__init__.py"):
        if path.is_file():
            return path
    return None


def _imported(tree: ast.AST) -> list[str]:
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names += [node.module, *(f"{node.module}.{alias.name}" for alias in node.names)]
    return names


def _parents(name: str) -> list[str]:
    parts = name.split(".")
    return [".".join(parts[:i]) for i in range(1, len(parts) + 1)]


def _closure(src: Path) -> set[Path]:
    todo = [p for p in (_module_file(src, m) for m in ROOT_MODULES) if p]
    seen: set[Path] = set()
    while todo:
        path = todo.pop()
        if path in seen:
            continue
        seen.add(path)
        names = [p for n in _imported(ast.parse(path.read_text(encoding="utf-8"))) for p in _parents(n)]
        todo += [p for p in (_module_file(src, n) for n in names) if p and p not in seen]
    return seen


def _data(src: Path, code: set[Path]) -> set[Path]:
    folders = {p.parent for p in code if p.parent != src}
    return {
        path
        for folder in folders
        for path in folder.rglob("*")
        if path.is_file() and path.suffix in DATA_SUFFIXES and not SKIP_PARTS & set(path.relative_to(src).parts)
    }


def hashed_files(root: Path) -> list[Path]:
    src = root / "src"
    code = _closure(src)
    models = root / MODELS_FILE
    return sorted({*code, *_data(src, code), *([models] if models.is_file() else [])})


def code_hash(root: Path) -> str:
    digest = hashlib.sha256()
    for path in hashed_files(root):
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def commit() -> str:
    return os.environ.get("EVAL_COMMIT") or "unknown"


def stamp_lines(root: Path) -> list[str]:
    return [f"Commit: {commit()}.", f"Code hash: {code_hash(root)}."]
