from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "site" / "data"
sys.path[:0] = [str(Path(__file__).parent), str(ROOT / "src")]

import site_evals  # noqa: E402
import site_interfaces  # noqa: E402
import site_rules  # noqa: E402


def facts() -> dict[str, Any]:
    return {
        "results.json": site_evals.results(ROOT),
        "latency.json": site_evals.latency(ROOT),
        "cases.json": site_evals.cases(ROOT),
        "commands.json": site_interfaces.commands(ROOT),
        "cli.json": site_interfaces.cli(),
        "openapi.json": site_interfaces.openapi(ROOT),
        "mcp.json": site_interfaces.mcp(),
        "examples.json": site_interfaces.examples(ROOT),
        "limits.json": site_rules.limits(),
        "errors.json": site_rules.errors(),
    }


def rendered() -> dict[str, str]:
    return {name: json.dumps(value, indent=2, ensure_ascii=False) + "\n" for name, value in facts().items()}


def main() -> int:
    DATA.mkdir(parents=True, exist_ok=True)
    for name, text in rendered().items():
        (DATA / name).write_text(text, encoding="utf-8")
        print(f"site-data: wrote site/data/{name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
