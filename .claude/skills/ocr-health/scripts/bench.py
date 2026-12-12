"""Time the model-free parse of every tests/corpus fixture in-process and compare with a per-file budget.

Usage: uv run python .claude/skills/ocr-health/scripts/bench.py [--runs 5] [--budget-ms 50] [--dir tests/corpus]

Each run uses a fresh in-memory service (no cache hit, no learning, no model). Prints one line per file:
``<name> median_ms=<x> max_ms=<y> status=<s> rows=<n>`` and exits 1 when a median is over budget or a parse failed.
"""

from __future__ import annotations

import argparse
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "src"))

from adapters.banks.toml_registry import TomlBankRegistry  # noqa: E402
from adapters.readers import FileReader  # noqa: E402
from adapters.recipes import MemoryRecipeStore  # noqa: E402
from adapters.store.memory import MemoryArtifactStore  # noqa: E402
from application.pipeline import ParseStatementService  # noqa: E402
from application.ports import ParseOptions, ParseRequest  # noqa: E402

MODEL_SUFFIXES = {".jpg", ".jpeg", ".png", ".heic", ".webp", ".tif", ".tiff", ".pdf"}
"""Files with these suffixes may need the model."""
OPTIONS = ParseOptions(use_agents=False, learn_recipes=False)
BUDGET_MS = 50
"""Median time per file in milliseconds. It matches the row in docs/limits.md."""


def fixtures(root: Path) -> list[Path]:
    return sorted(
        p for p in root.iterdir() if Path(f"{p}.truth.csv").exists() and p.suffix.lower() not in MODEL_SUFFIXES
    )


def parse_once(data: bytes, name: str) -> tuple[float, str, int]:
    svc = ParseStatementService(
        reader=FileReader(), store=MemoryArtifactStore(), banks=TomlBankRegistry(), recipes=MemoryRecipeStore()
    )
    start = time.perf_counter()
    result = svc.parse(ParseRequest(data=data, filename=name, options=OPTIONS))
    elapsed = (time.perf_counter() - start) * 1000
    return elapsed, str(result.metadata.status), result.metadata.quality.rows


def bench(path: Path, runs: int) -> tuple[float, float, str, int]:
    """A warm-up parse first absorbs the first-use imports."""
    data = path.read_bytes()
    parse_once(data, path.name)
    times, status, rows = [], "?", 0
    for _ in range(runs):
        ms, status, rows = parse_once(data, path.name)
        times.append(ms)
    return statistics.median(times), max(times), status, rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Time model-free parses of the corpus against a budget.")
    parser.add_argument("--dir", type=Path, default=ROOT / "tests" / "corpus", help="fixture folder")
    parser.add_argument("--runs", type=int, default=5, help="timed runs per file (default 5)")
    parser.add_argument(
        "--budget-ms", type=float, default=float(BUDGET_MS), help=f"max median per file (default {BUDGET_MS})"
    )
    args = parser.parse_args(argv)
    over = 0
    for path in fixtures(args.dir):
        median, worst, status, rows = bench(path, args.runs)
        bad = median > args.budget_ms or status == "failed"
        over += bad
        flag = "  OVER" if median > args.budget_ms else ""
        print(f"{path.name} median_ms={median:.1f} max_ms={worst:.1f} status={status} rows={rows}{flag}")
    print(f"{over} over budget or failed (budget {args.budget_ms:.0f} ms median, {args.runs} runs)")
    return 1 if over else 0


if __name__ == "__main__":
    raise SystemExit(main())
