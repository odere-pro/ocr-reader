"""Compact Markdown fact sheet of ocr-reader, built by importing and introspecting the code.

Usage: uv run python .claude/skills/ocr-facts/scripts/facts.py [--section NAME ...] [--list] [--strict]

Read-only: no files written, no network, no model calls. A failing section prints ``- error: ...`` and the run goes on.
"""

from __future__ import annotations

import argparse
import ast
import asyncio
import dataclasses
import importlib
import inspect
import os
import re
import sys
import tomllib
import typing
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "src"))

SKIP_DIRS = {".venv", "out", "tmp", "data", ".git", "node_modules", "__pycache__", ".pytest_cache", ".ruff_cache"}
SOFT_LINES = 300

# (label, module, attribute); "Class.field" reads a pydantic field default.
LIMITS = [
    ("max_bytes (config default)", "wiring", "ReaderConfig.max_bytes"),
    ("max upload bytes (API)", "adapters.api.app", "DEFAULT_MAX_UPLOAD"),
    ("max bytes (MCP)", "adapters.mcp.core", "DEFAULT_MAX_BYTES"),
    ("zip max unzipped bytes", "adapters.readers.detect", "MAX_UNZIPPED"),
    ("zip max entries", "adapters.readers.detect", "MAX_ZIP_ENTRIES"),
    ("zip max ratio", "adapters.readers.detect", "MAX_ZIP_RATIO"),
    ("image pixel cap", "adapters.readers.images", "MAX_PIXELS"),
    ("sheet row cap", "adapters.readers.sheets", "MAX_ROWS"),
    ("sheet column cap", "adapters.readers.sheets", "MAX_COLS"),
    ("PDF page ceiling", "adapters.readers", "MAX_PDF_PAGES"),
    ("OFX transaction cap", "adapters.readers.ofx", "MAX_TXNS"),
    ("MCP preview rows (default)", "adapters.mcp.tools", "DEFAULT_PREVIEW_ROWS"),
    ("MCP preview rows (max)", "adapters.mcp.tools", "MAX_PREVIEW_ROWS"),
    ("MCP page limit (default)", "adapters.mcp.tools", "DEFAULT_PAGE_LIMIT"),
    ("MCP page limit (max)", "adapters.mcp.tools", "MAX_PAGE_LIMIT"),
    ("MCP max concurrent jobs", "adapters.mcp.core", "DEFAULT_MAX_JOBS"),
    ("API max concurrent jobs", "adapters.api.app", "DEFAULT_MAX_JOBS"),
    ("model gate (max concurrent model calls)", "wiring", "ReaderConfig.max_concurrent_model_calls"),
    ("num_ctx", "wiring", "ReaderConfig.num_ctx"),
    ("keep_alive", "wiring", "ReaderConfig.keep_alive"),
    ("text_timeout_s", "wiring", "ReaderConfig.text_timeout_s"),
    ("model_timeout_s", "wiring", "ReaderConfig.model_timeout_s"),
    ("model connect timeout s", "adapters.models.http", "CONNECT_TIMEOUT_S"),
    ("dashboard max rows", "adapters.dashboard.server", "MAX_ROWS"),
]


def table(header: list[str], rows: list[list[object]]) -> list[str]:
    def cell(value: object) -> str:
        return str(value).replace("|", "\\|").replace("\n", " ")

    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join(cell(c) for c in row) + " |" for row in rows]
    return out


def type_name(annotation: object) -> str:
    if isinstance(annotation, type):
        return annotation.__name__
    return str(annotation).replace("typing.", "").replace("collections.abc.", "")


def field_default(info: object) -> object:
    default = getattr(info, "default", None)
    if type(default).__name__ == "PydanticUndefinedType":
        factory = getattr(info, "default_factory", None)
        return factory() if factory else "(required)"
    return default


def section_version() -> list[str]:
    from application.settings import DEFAULT_MODEL
    from domain.report import CSV_COLUMNS, SCHEMA_VERSION, ProcessMetadata
    from wiring import tool_version

    status = typing.get_args(ProcessMetadata.model_fields["status"].annotation)
    return [
        f"- **package version:** `{tool_version()}`",
        f"- **SCHEMA_VERSION:** `{SCHEMA_VERSION}`",
        f"- **CSV_COLUMNS:** {', '.join(f'`{c}`' for c in CSV_COLUMNS)}",
        f"- **ProcessMetadata.status:** {', '.join(f'`{s}`' for s in status)}",
        f"- **DEFAULT_MODEL:** `{DEFAULT_MODEL}`",
    ]


def _option_text(param: object) -> str:
    opts = "/".join(getattr(param, "opts", []) or [getattr(param, "name", "?")])
    default = getattr(param, "default", None)
    return f"`{opts}`" + ("" if default in (None, False, ()) else f"={default}")


def _walk_commands(command: object, prefix: str, rows: list[list[object]]) -> None:
    commands = getattr(command, "commands", None)
    for name in sorted(commands or {}):
        sub = commands[name]
        full = f"{prefix} {name}".strip()
        params = [p for p in sub.params if "--help" not in getattr(p, "opts", [])]
        options = ", ".join(_option_text(p) for p in params)
        help_line = (sub.help or "").strip().splitlines()[0] if sub.help else ""
        rows.append([f"`{full}`", options or "-", help_line])
        _walk_commands(sub, full, rows)


def section_cli() -> list[str]:
    import typer.main

    from adapters.cli.app import app

    rows: list[list[object]] = []
    _walk_commands(typer.main.get_command(app), "", rows)
    note = "- **bare path:** `ocr-reader <file>` runs `parse` (`main()` inserts it into argv)."
    return [note, *table(["command", "options (default)", "help"], rows)]


def section_config() -> list[str]:
    from wiring import ReaderConfig

    rows = [[f"`{n}`", type_name(i.annotation), f"`{field_default(i)}`"] for n, i in ReaderConfig.model_fields.items()]
    presets = re.findall(r'preset == "([^"]+)"', inspect.getsource(ReaderConfig.from_toml))
    base = ReaderConfig()
    diffs = [f"{k}={v}" for k, v in ReaderConfig.m1_32gb().model_dump().items() if v != getattr(base, k)]
    out = table(["field", "type", "default"], rows)
    out.append(f"- **`from_toml` presets:** {', '.join(f'`{p}`' for p in presets) or 'none'}")
    out.append(f"- **`m1-32gb` differs from default in:** {', '.join(diffs) or 'nothing'}")
    return out


def section_errors() -> list[str]:
    from domain.errors import ERROR_SPECS, ErrorSpec

    names = [f.name for f in dataclasses.fields(ErrorSpec) if f.name != "hint"]
    rows = [[f"`{code}`", *(getattr(spec, n) for n in names)] for code, spec in ERROR_SPECS.items()]
    return table(["code", *names], rows)


def _flatten_routes(routes: typing.Iterable[typing.Any], prefix: str, rows: list[list[object]]) -> None:
    """FastAPI wraps an included router in one entry: walk into it, with the include prefix."""
    for route in routes:
        inner = getattr(route, "original_router", None)
        if inner is not None:
            _flatten_routes(inner.routes, prefix + route.include_context.prefix + inner.prefix, rows)
            continue
        methods = sorted(m for m in (getattr(route, "methods", None) or []) if m != "HEAD")
        path = getattr(route, "path", None)
        if path is not None:
            rows.append([",".join(methods) or "-", f"`{prefix}{path}`", getattr(route, "name", "-")])


def section_api() -> list[str]:
    try:
        from adapters.api.app import create_app
    except ModuleNotFoundError as exc:
        return [f"- skipped: {exc.name} is not installed"]
    rows: list[list[object]] = []
    _flatten_routes(create_app(service_factory=lambda: None).routes, "", rows)
    return table(["method", "path", "endpoint"], rows)


def _schema_params(schema: dict[str, typing.Any]) -> str:
    required = set(schema.get("required", []))
    parts = []
    for name, prop in (schema.get("properties") or {}).items():
        parts.append(f"{name}={prop['default']!r}" if "default" in prop else f"{name}{'' if name in required else '?'}")
    return ", ".join(parts)


def section_mcp() -> list[str]:
    try:
        from adapters.mcp.core import create_server
    except ModuleNotFoundError as exc:
        return [f"- skipped: {exc.name} is not installed"]

    async def collect() -> tuple[list[typing.Any], list[typing.Any], list[typing.Any]]:
        server = create_server(service_factory=lambda: None)  # type: ignore[arg-type,return-value]
        return await server.list_tools(), await server.list_resources(), await server.list_resource_templates()

    tools, resources, templates = asyncio.run(collect())
    out = table(["tool", "parameters"], [[f"`{t.name}`", _schema_params(t.inputSchema)] for t in tools])
    rows = [[f"`{r.uri}`", "resource"] for r in resources] + [[f"`{t.uriTemplate}`", "template"] for t in templates]
    return [*out, "", *table(["uri", "kind"], rows)]


def section_readers() -> list[str]:
    import pkgutil

    from adapters import readers
    from adapters.readers.detect import sniff

    names = sorted(m.name for m in pkgutil.iter_modules(readers.__path__))
    doc = inspect.getdoc(sniff) or ""
    found = re.search(r"file_type:\s*([\w, \n]+)", doc)
    types = [t.strip() for t in (found.group(1) if found else "").replace("\n", " ").split(",") if t.strip()]
    return [
        f"- **reader modules:** {', '.join(f'`{n}`' for n in names)}",
        f"- **sniff() file types:** {', '.join(f'`{t}`' for t in types) or 'not found'}",
    ]


def _limit(module: str, attr: str) -> object:
    mod = importlib.import_module(module)
    if "." in attr:
        cls, field = attr.split(".")
        return field_default(getattr(mod, cls).model_fields[field])
    return getattr(mod, attr)


def section_limits() -> list[str]:
    rows = []
    for label, module, attr in LIMITS:
        try:
            value: object = f"`{_limit(module, attr)}`"
        except Exception:  # a renamed constant must not stop the sheet
            value = "not found"
        rows.append([label, value, f"`{module}.{attr}`"])
    return table(["limit", "value", "where"], rows)


def _first_recipe(following: list[str]) -> str | None:
    """First recipe line of the target whose rule starts just above ``following``; None if it has no recipe."""
    for line in following:
        if line.startswith("\t") and line.strip():
            return line.strip()
        if line.strip() and not line.startswith(("#", "\t")):
            return None
    return None


def section_make() -> list[str]:
    rows = []
    lines = (ROOT / "Makefile").read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(lines):
        target = re.match(r"([A-Za-z0-9_.-]+):(?!=)", line)
        if not target or target.group(1).startswith("."):
            continue
        recipe = _first_recipe(lines[i + 1 :])
        deps = line.split(":", 1)[1].strip()
        shown = f"`{recipe[:100]}`" if recipe else (f"(runs: {deps})" if deps else "-")
        rows.append([f"`{target.group(1)}`", shown])
    return table(["target", "first recipe line"], rows)


def _line_limit() -> int:
    text = (ROOT / "tests" / "test_size_limits.py").read_text(encoding="utf-8")
    found = re.search(r"MAX_LINES\s*=\s*(\d+)", text)
    return int(found.group(1)) if found else 350


def section_modules() -> list[str]:
    limit = _line_limit()
    counts = [(len(p.read_text(encoding="utf-8").splitlines()), p) for p in (ROOT / "src").rglob("*.py")]
    counts.sort(key=lambda x: (-x[0], str(x[1])))
    rows = []
    for n, path in counts:
        mark = f"OVER {limit}" if n > limit else (f">= {SOFT_LINES}" if n >= SOFT_LINES else "")
        rows.append([f"`{path.relative_to(ROOT)}`", n, mark])
    return [
        f"- **limit:** {limit} lines per file (`tests/test_size_limits.py`); {SOFT_LINES}+ is marked.",
        *table(["file", "lines", "mark"], rows),
    ]


def section_tests() -> list[str]:
    files = sorted((ROOT / "tests").rglob("test_*.py"))
    count = 0
    for f in files:
        tree = ast.parse(f.read_text(encoding="utf-8"))
        count += sum(
            isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef) and n.name.startswith("test") for n in ast.walk(tree)
        )
    cfg = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["pytest"]["ini_options"]
    return [
        f"- **test files:** {len(files)}",
        f"- **test functions:** {count} (parametrized cases not expanded)",
        f"- **addopts:** `{cfg.get('addopts', '')}`",
        f"- **markers:** {'; '.join(f'`{m}`' for m in cfg.get('markers', [])) or 'none'}",
    ]


def section_docs() -> list[str]:
    rows = []
    for base, dirs, names in os.walk(ROOT):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(names):
            if name.endswith(".md"):
                path = Path(base) / name
                rows.append([f"`{path.relative_to(ROOT)}`", len(path.read_text(encoding="utf-8").splitlines())])
    return table(["file", "lines"], rows)


def section_skills() -> list[str]:
    rows = []
    for path in sorted((ROOT / ".claude" / "skills").glob("*/SKILL.md")):
        head = path.read_text(encoding="utf-8").split("---")
        meta = dict(re.findall(r"^(\w+):\s*(.+)$", head[1] if len(head) > 2 else "", re.M))
        rows.append([f"`{meta.get('name', path.parent.name)}`", meta.get("description", "(none)")])
    return table(["skill", "description"], rows) if rows else ["- none"]


SECTIONS: dict[str, Callable[[], list[str]]] = {
    "version": section_version,
    "cli": section_cli,
    "config": section_config,
    "errors": section_errors,
    "api": section_api,
    "mcp": section_mcp,
    "readers": section_readers,
    "limits": section_limits,
    "make": section_make,
    "modules": section_modules,
    "tests": section_tests,
    "docs": section_docs,
    "skills": section_skills,
}


def main() -> int:
    parser = argparse.ArgumentParser(description="Print a Markdown fact sheet of ocr-reader.")
    parser.add_argument("--section", action="append", choices=list(SECTIONS), help="section to print (repeatable)")
    parser.add_argument("--list", action="store_true", help="print section names and exit")
    parser.add_argument("--strict", action="store_true", help="exit 1 if any section failed")
    args = parser.parse_args()
    if args.list:
        print("\n".join(SECTIONS))
        return 0
    failed = False
    for name in args.section or list(SECTIONS):
        print(f"## {name}\n")
        try:
            lines = SECTIONS[name]()
        except Exception as exc:  # one broken section must not hide the rest
            failed = True
            lines = [f"- error: {type(exc).__name__}: {exc}"]
        print("\n".join(lines) + "\n")
    return 1 if failed and args.strict else 0


if __name__ == "__main__":
    sys.exit(main())
