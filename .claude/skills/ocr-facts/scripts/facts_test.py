import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
SCRIPT = Path(__file__).resolve().parent / "facts.py"
SECTIONS = [
    "version", "cli", "config", "errors", "api", "mcp", "readers", "limits", "make", "modules", "tests", "docs",
    "skills", "models",
]  # fmt: skip


def run_facts(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        [sys.executable, str(SCRIPT), *args], capture_output=True, text=True, cwd=ROOT, timeout=30, check=False
    )


def git_status() -> str:
    return subprocess.run(
        ["git", "status", "--porcelain"],  # noqa: S607
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=True,
    ).stdout


@pytest.fixture(scope="module")
def full() -> subprocess.CompletedProcess[str]:
    return run_facts("--strict")


@pytest.mark.req("REQ-31")
def test_full_run_exits_zero_with_no_section_error(full: subprocess.CompletedProcess[str]) -> None:
    assert full.returncode == 0, full.stderr
    assert "- error:" not in full.stdout


@pytest.mark.req("REQ-31")
@pytest.mark.parametrize(
    "fact",
    ["`/v1/statements/parse`", "`qwen3.5:latest`", "`parse_statement`", "SCHEMA_VERSION:** `3.1`"],
)
def test_known_facts_present(full: subprocess.CompletedProcess[str], fact: str) -> None:
    assert fact in full.stdout


@pytest.mark.req("REQ-31")
@pytest.mark.parametrize("row_start", ["| `parse` |", "| `recipes list` |"])
def test_cli_table_has_command_rows(full: subprocess.CompletedProcess[str], row_start: str) -> None:
    assert any(line.startswith(row_start) for line in full.stdout.splitlines())


@pytest.mark.req("REQ-31")
def test_error_code_with_http_status(full: subprocess.CompletedProcess[str]) -> None:
    row = next(line for line in full.stdout.splitlines() if "`file_too_large`" in line)
    assert "413" in row


@pytest.mark.req("REQ-31")
def test_every_section_has_a_heading(full: subprocess.CompletedProcess[str]) -> None:
    headings = [line for line in full.stdout.splitlines() if line.startswith("## ")]
    assert headings == [f"## {name}" for name in SECTIONS]


@pytest.mark.req("REQ-31")
def test_section_flag_prints_only_that_section() -> None:
    res = run_facts("--section", "errors")
    assert res.returncode == 0
    headings = [line for line in res.stdout.splitlines() if line.startswith("## ")]
    assert headings == ["## errors"]
    assert "`file_too_large`" in res.stdout


@pytest.mark.req("REQ-31")
def test_list_names_every_section() -> None:
    res = run_facts("--list")
    assert res.returncode == 0
    assert res.stdout.split() == SECTIONS


@pytest.mark.req("REQ-31")
def test_run_creates_no_files() -> None:
    before = git_status()
    run_facts()
    assert git_status() == before


@pytest.mark.req("REQ-31")
def test_models_section_prints_routes_digests_and_the_sidecar_socket() -> None:
    res = run_facts("--section", "models", "--strict")
    assert res.returncode == 0, res.stdout
    out = res.stdout
    assert "| `local/qwen` | `ollama` | `app` | `127.0.0.1` | `qwen3.5:latest` | `d63f830f28d5` |" in out
    gemma = "| `openrouter/gemma-3-27b` | `openrouter` | `eval` | `openrouter.ai` | `google/gemma-3-27b-it` | none |"
    assert gemma in out
    assert "`OCR_SIDECAR_SOCKET`: `/run/ocr-sidecar/sidecar.sock`" in out
    assert "https://" not in out
