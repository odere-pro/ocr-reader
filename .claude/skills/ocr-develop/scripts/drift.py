"""Check that the code still matches the product idea in the root AGENTS.md (the non-negotiable rules).

Usage: uv run python .claude/skills/ocr-develop/scripts/drift.py [--only NAME ...]

Prints one ``PASS|FAIL <check> <detail>`` line per check and exits 1 on any FAIL. Read-only, no network, no model.
Change an expected value here only together with a decision record in docs/adr/.
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
import tomllib
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
SRC = ROOT / "src"
sys.path.insert(0, str(ROOT / "src"))

M1_BUDGET = {"num_ctx": 8192, "model": "qwen3.5:latest", "max_concurrent_model_calls": 1}
LOCAL_HOSTS = {"127.0.0.1", "::1", "localhost"}
MODEL_FREE_READERS = ("camt053.py", "mt940.py", "ofx.py")
"""Deterministic formats: never reach a model."""
MODEL_IMPORTS = ("adapters.models", "httpx")
MAX_MODULE_LINES = 350
RUNTIME_DEPS = {
    "defusedxml",
    "httpx",
    "pdfplumber",
    "pillow",
    "pydantic",
    "pypdfium2",
    "python-calamine",
    "rich",
    "tomli-w",
    "typer",
}

Result = tuple[bool, str]


def check_m1_budget() -> Result:
    from wiring import ReaderConfig

    cfg = ReaderConfig()
    actual = {key: getattr(cfg, key) for key in M1_BUDGET}
    wrong = {k: v for k, v in actual.items() if v != M1_BUDGET[k]}
    detail = " ".join(f"{k}={v}" for k, v in actual.items())
    return not wrong, detail if not wrong else f"{detail} (expected {M1_BUDGET})"


def check_local_only() -> Result:
    from wiring import ReaderConfig

    hosts = set(ReaderConfig().allowed_model_hosts)
    extra = hosts - LOCAL_HOSTS
    return not extra, f"allowed_model_hosts={sorted(hosts)}" + (f" (not local: {sorted(extra)})" if extra else "")


def imported_modules(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def check_model_free_readers() -> Result:
    bad = []
    for name in MODEL_FREE_READERS:
        mods = imported_modules(SRC / "adapters" / "readers" / name)
        bad += [f"{name} imports {m}" for m in sorted(mods) if m.startswith(MODEL_IMPORTS)]
    return not bad, "; ".join(bad) or f"{', '.join(MODEL_FREE_READERS)} import no model client"


def check_module_size() -> Result:
    sizes = [(len(p.read_text(encoding="utf-8").splitlines()), p) for p in SRC.rglob("*.py")]
    over = [f"{p.relative_to(ROOT)}={n}" for n, p in sorted(sizes, reverse=True) if n > MAX_MODULE_LINES]
    largest = max(sizes)
    ok_detail = f"largest {largest[1].relative_to(ROOT)}={largest[0]} (max {MAX_MODULE_LINES})"
    return not over, ", ".join(over) or ok_detail


def check_schema_version() -> Result:
    from domain.report import SCHEMA_VERSION

    match = re.search(r"schema `([0-9.]+)`", (ROOT / "AGENTS.md").read_text(encoding="utf-8"))
    documented = match.group(1) if match else None
    ok = documented == SCHEMA_VERSION
    return ok, f"code={SCHEMA_VERSION} AGENTS.md={documented}"


def check_composition_root() -> Result:
    hits = []
    for path in SRC.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "ParseStatementService":
                hits.append(path.relative_to(ROOT).as_posix())
    others = sorted(set(hits) - {"src/wiring.py"})
    return not others, "; ".join(f"built in {p}" for p in others) or "only src/wiring.py builds the service"


def dep_name(spec: str) -> str:
    return re.split(r"[<>=!~\[; ]", spec, maxsplit=1)[0].lower()


def check_runtime_deps() -> Result:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    deps = {dep_name(s) for s in project["dependencies"]}
    added, removed = sorted(deps - RUNTIME_DEPS), sorted(RUNTIME_DEPS - deps)
    if added or removed:
        return False, f"added={added} removed={removed}"
    return True, f"{len(deps)} runtime dependencies, as expected"


CHECKS: dict[str, Callable[[], Result]] = {
    "m1-budget": check_m1_budget,
    "local-only": check_local_only,
    "model-free-readers": check_model_free_readers,
    "module-size": check_module_size,
    "schema-version": check_schema_version,
    "composition-root": check_composition_root,
    "runtime-deps": check_runtime_deps,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check the code against the product idea in AGENTS.md.")
    parser.add_argument("--only", nargs="+", choices=sorted(CHECKS), help="run only these checks")
    args = parser.parse_args(argv)
    failed = 0
    for name in args.only or CHECKS:
        ok, detail = CHECKS[name]()
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'} {name} {detail}")
    print(f"{failed} failed of {len(args.only or CHECKS)}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
