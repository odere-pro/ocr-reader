from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
RESULTS = ROOT / "eval" / "RESULTS.md"
DEFAULT_MODEL = "qwen3.5:latest"
DEFAULT_RUNS = 5
HEAD_KEYS = ("Model", "Route", "Overall", "Model digest")
EXIT_OK, EXIT_FAIL, EXIT_ERROR = 0, 1, 2
CODE_HASH = "- Code hash: "
LATENCY = "p95_latency_s"
EXPECTED = " (expected for a model route)"


def make_command(args: argparse.Namespace) -> list[str]:
    if args.command == "run":
        return ["make", "eval", "run", f"MODEL={args.model}", f"RUNS={args.runs}"]
    if args.command == "compare":
        return ["make", "eval", "compare", f"MODELS={args.models}", f"RUNS={args.runs}"]
    return ["make", "eval", "hash"]


def head_lines(text: str) -> list[str]:
    found: dict[str, str] = {}
    for line in text.splitlines():
        key, _, value = line.removeprefix("- ").partition(": ")
        if line.startswith("- ") and key in HEAD_KEYS and key not in found:
            found[key] = value
    return [f"{key}: {found[key]}" for key in HEAD_KEYS if key in found]


def _expected(metric: str, model_route: bool) -> str:
    return EXPECTED if model_route and metric.startswith(LATENCY) else ""


def failed_rows(text: str) -> list[str]:
    rows = [[c.strip() for c in line.strip("|").split("|")] for line in text.splitlines() if line.startswith("| ")]
    model_route = "- Route: replay" not in text
    return [
        f"FAIL {r[0]} {r[1]} {r[2]}: {r[3]}{_expected(r[0], model_route)}"
        for r in rows
        if len(r) == 5 and r[4] == "FAIL"
    ]


def tree_hash() -> str:
    sys.path.insert(0, str(ROOT / "eval"))
    from evaltask.stamp import code_hash

    return code_hash(ROOT)


def stale_lines(text: str, current: str) -> list[str]:
    recorded = next(
        (ln.removeprefix(CODE_HASH).rstrip(".") for ln in text.splitlines() if ln.startswith(CODE_HASH)), None
    )
    if recorded is None or recorded == current:
        return []
    return [
        f"STALE: the code hash {recorded} is not the code hash of this tree; run `make eval run MODEL=replay RUNS=1`"
    ]


def results(file: Path) -> int:
    if not file.is_file():
        print(f"evals: no results file {file}; run `make eval run MODEL=replay RUNS=1`", file=sys.stderr)
        return EXIT_ERROR
    text = file.read_text(encoding="utf-8")
    stale = stale_lines(text, tree_hash())
    print("\n".join([*head_lines(text), *failed_rows(text), *stale]))
    return EXIT_OK if "- Overall: PASS" in text and not stale else EXIT_FAIL


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(description="Run the ocr-reader evals through make and read eval/RESULTS.md.")
    sub = top.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="make eval run")
    run.add_argument("--model", default=DEFAULT_MODEL)
    compare = sub.add_parser("compare", help="make eval compare")
    compare.add_argument("--models", default=DEFAULT_MODEL)
    hashed = sub.add_parser("hash", help="make eval hash")
    for one in (run, compare):
        one.add_argument("--runs", type=int, default=DEFAULT_RUNS)
    for one in (run, compare, hashed):
        one.add_argument("--dry-run", action="store_true")
    read = sub.add_parser("results", help="read eval/RESULTS.md")
    read.add_argument("--file", type=Path, default=RESULTS)
    return top


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if args.command == "results":
        return results(args.file)
    command = make_command(args)
    if args.dry_run:
        print(" ".join(command))
        return EXIT_OK
    return subprocess.run(command, cwd=ROOT, check=False).returncode  # noqa: S603


if __name__ == "__main__":
    sys.exit(main())
