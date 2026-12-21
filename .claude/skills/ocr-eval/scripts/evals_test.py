from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
SCRIPT = Path(__file__).resolve().parent / "evals.py"

SAMPLE = """---
description: "x"
---

# Eval results: .

- Date: 2026-12-16T01:03:41+00:00
- Model: replay
- Route: replay
- Cases: 56 (16 held-out test, 40 dev), 1 runs each
- Overall: FAIL

## Run notes

- Failed thresholds: amounts_exact.
- Model digest: replay.

## Thresholds

| Metric | Req | Target | Value | Status |
|---|---|---|---|---|
| amounts_exact | REQ-08 | >= 1 | 0.900 = 9 of 10 | FAIL |
| balance_chain | REQ-11 | >= 1 | 1.000 = 3 of 3 | PASS |
"""


def run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        [sys.executable, str(SCRIPT), *args], capture_output=True, text=True, cwd=ROOT, timeout=30, check=False
    )


@pytest.mark.req("REQ-31")
@pytest.mark.parametrize(
    ("args", "command"),
    [
        (("run",), "make eval run MODEL=qwen3.5:latest RUNS=5"),
        (("run", "--model", "replay", "--runs", "1"), "make eval run MODEL=replay RUNS=1"),
        (("compare", "--models", "replay qwen3.5:latest"), "make eval compare MODELS=replay qwen3.5:latest RUNS=5"),
        (("hash",), "make eval hash"),
    ],
)
def test_dry_run_prints_the_make_command(args: tuple[str, ...], command: str) -> None:
    res = run(*args, "--dry-run")
    assert res.returncode == 0, res.stderr
    assert res.stdout.strip() == command


@pytest.mark.req("REQ-31")
def test_results_prints_the_head_and_each_failed_threshold(tmp_path: Path) -> None:
    file = tmp_path / "RESULTS.md"
    file.write_text(SAMPLE, encoding="utf-8")
    res = run("results", "--file", str(file))
    assert res.returncode == 1
    lines = res.stdout.splitlines()
    assert lines[:4] == ["Model: replay", "Route: replay", "Overall: FAIL", "Model digest: replay."]
    assert "FAIL amounts_exact REQ-08 >= 1: 0.900 = 9 of 10" in lines
    assert not any("balance_chain" in line for line in lines)


@pytest.mark.req("REQ-31")
def test_results_reads_the_live_file_and_exits_on_its_verdict() -> None:
    res = run("results")
    text = (ROOT / "eval" / "RESULTS.md").read_text(encoding="utf-8")
    fresh = not any(line.startswith("STALE") for line in res.stdout.splitlines())
    assert res.returncode == (0 if "- Overall: PASS" in text and fresh else 1)
    assert res.stdout.splitlines()[2].startswith("Overall: ")


@pytest.mark.req("REQ-31")
def test_results_without_a_file_exits_two(tmp_path: Path) -> None:
    res = run("results", "--file", str(tmp_path / "none.md"))
    assert res.returncode == 2
    assert "no results file" in res.stderr


@pytest.mark.req("REQ-31")
def test_results_of_older_code_are_stale_even_when_they_pass(tmp_path: Path) -> None:
    file = tmp_path / "RESULTS.md"
    file.write_text(SAMPLE.replace("Overall: FAIL", "Overall: PASS") + "- Code hash: 0000.\n", encoding="utf-8")
    res = run("results", "--file", str(file))
    assert res.returncode == 1
    assert any(
        line.startswith("STALE: the code hash 0000 is not the code hash of this tree")
        for line in res.stdout.splitlines()
    )


@pytest.mark.req("REQ-27")
def test_a_p95_fail_on_a_model_route_is_marked_expected(tmp_path: Path) -> None:
    text = SAMPLE.replace("Route: replay", "Route: ollama").replace(
        "| balance_chain |", "| p95_latency_s | REQ-27 | <= 3 | 190.058 | FAIL |\n| balance_chain |"
    )
    file = tmp_path / "RESULTS.md"
    file.write_text(text, encoding="utf-8")
    lines = run("results", "--file", str(file)).stdout.splitlines()
    assert "FAIL p95_latency_s REQ-27 <= 3: 190.058 (expected for a model route)" in lines
