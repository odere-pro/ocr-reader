"""Speed budget for the default suite. The suite is `-m "not model"` under `pytest -n auto`."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
BUDGET_SECONDS = 60
"""Wall time of `make test` on the dev MacBook; measured about 13 s."""
SLOW_TEST_SECONDS = 1.0
"""A default-suite test above this is shrunk or marked `slow`."""


@pytest.mark.req("REQ-27")
def test_default_suite_is_filtered_and_parallel_tooling_is_installed() -> None:
    cfg = tomllib.loads((ROOT / "pyproject.toml").read_text())
    assert "not model" in cfg["tool"]["pytest"]["ini_options"]["addopts"]
    assert any(d.startswith("pytest-xdist") for d in cfg["dependency-groups"]["dev"])


@pytest.mark.req("REQ-27")
def test_make_targets_run_pytest_in_parallel() -> None:
    """One stack. Nothing beside a clock."""
    make = (ROOT / "Makefile").read_text()
    runs = [line for line in make.splitlines() if re.search(r"uv run pytest\b", line) and "-m model" not in line]
    assert runs
    for line in runs:
        one_process = (
            "test_golden.py",
            "tests/test_interface_parity.py",
            "docker/image_test.py",
            "-m timing",
        )
        if any(name in line for name in one_process):
            continue
        assert "-n auto" in line, line
    assert SLOW_TEST_SECONDS == 1.0


@pytest.mark.req("REQ-27")
def test_timing_tests_run_alone_and_still_gate() -> None:
    make = (ROOT / "Makefile").read_text()
    body = make.split("\ntest-timing:\n", 1)[1].split("\n\n", 1)[0]
    assert "-m timing" in body
    assert not re.search(r"-n\s|--cov", body)
    assert 'PARALLEL := "not model and not timing"' in make
    for target in ("test", "qa"):
        steps = make.split(f"\n{target}:\n", 1)[1].split("\n\n", 1)[0]
        assert "-m $(PARALLEL)" in steps
        assert "test-timing" in steps


@pytest.mark.req("REQ-27")
@pytest.mark.parametrize(
    ("path", "test"),
    [
        ("tests/test_inspect_speed.py", "test_inspect_stays_within_its_time_budget"),
        ("tests/test_limits.py", "test_cli_help_starts_within_budget"),
        ("tests/test_limits.py", "test_structured_file_parses_with_no_model_within_budget"),
        (".claude/skills/ocr-health/scripts/bench_test.py", "test_corpus_parses_within_budget"),
        (".claude/hooks/post_edit_ruff_test.py", "test_answers_a_five_megabyte_write_within_a_second"),
    ],
)
def test_each_budget_test_is_marked_timing(path: str, test: str) -> None:
    source = (ROOT / path).read_text()
    assert re.search(rf"@pytest\.mark\.timing\n(?: *@.*\n)* *def {test}\(", source)


@pytest.mark.req("REQ-27")
def test_model_target_runs_in_one_process() -> None:
    make = (ROOT / "Makefile").read_text()
    model = [line for line in make.splitlines() if "-m model" in line and "test_model_e2e" in line]
    assert model
    for line in model:
        assert not re.search(r"\s-n\s", line), line


@pytest.mark.req("REQ-27")
def test_make_test_times_the_suite_and_enforces_the_budget() -> None:
    """A timed target inside qa would make qa flaky."""
    make = (ROOT / "Makefile").read_text()
    assert re.search(rf"^TEST_BUDGET \?= {BUDGET_SECONDS}$", make, re.M)
    body = make.split("\ntest:\n", 1)[1].split("\n\n", 1)[0]
    assert "date +%s" in body
    assert "-le $(TEST_BUDGET)" in body
    qa = make.split("\nqa:\n", 1)[1].split("\n\n", 1)[0]
    assert "$(MAKE) test" not in qa
