from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

from adapters.api import routes
from adapters.cli import servers
from adapters.container import inspector
from adapters.container import run as container
from adapters.dashboard import server as dashboard
from adapters.mcp import resources, tools
from adapters.readers import ofx
from adapters.sidecar import serve as sidecar_serve
from adapters.sidecar.settings import SidecarSettings
from adapters.sidecar_client import link as sidecar_link
from adapters.store import capped
from adapters.telemetry import progress, queries, sqlite
from adapters.worker import frames
from adapters.worker import serve as worker
from application.model_calls.untrusted import MAX_CELL_CHARS
from domain.checks.gates import input_quality
from domain.kernel.values import values
from domain.statement.recipe import safe_pattern
from ocr_reader import ReaderConfig
from ops.frames import config as sidecar_frames

from . import (
    test_docs_style,
    test_feature_folders,
    test_limits,
    test_make_targets,
    test_no_free_text,
    test_size_limits,
    test_suite_budget,
)

ROOT = Path(__file__).resolve().parent.parent
DOC = ROOT / "docs" / "limits.md"
CFG = ReaderConfig()
_BENCH = importlib.util.spec_from_file_location("bench", ROOT / ".claude/skills/ocr-health/scripts/bench.py")
assert _BENCH is not None
assert _BENCH.loader is not None
bench = importlib.util.module_from_spec(_BENCH)
_BENCH.loader.exec_module(bench)
ROUTES = (ROOT / "dashboard-ui" / "src" / "routes.ts").read_text(encoding="utf-8")
(REFRESH_MS,) = re.findall(r"^export const REFRESH_MS = (\d+);$", ROUTES, re.M)

VALUES = {
    "Module lines": str(test_size_limits.MAX_LINES),
    "Docstrings, comments and lint directive reasons in code, config, script and build files": str(
        test_no_free_text.MAX_FREE_TEXT
    ),
    "Feature folders without AGENTS.md, TODO.md or tests": str(test_feature_folders.MAX_FOLDERS_WITHOUT_DOCS),
    "STE findings in Markdown files, at `ste_level` 1 or more": str(test_docs_style.MAX_STE_FINDINGS),
    "Core coverage (domain, application)": f"{test_make_targets.CORE_COV_MIN} %",
    "Adapter coverage (adapters, security, wiring)": f"{test_make_targets.ADAPTER_COV_MIN} %",
    "Amount digits": str(values.MAX_AMOUNT_DIGITS),
    "OFX entries per file": str(ofx.MAX_TXNS),
    "Pattern skip: text cut to": f"{safe_pattern.MAX_MATCH_CHARS} chars",
    "Pattern skip: match step budget": str(safe_pattern.STEP_BUDGET),
    "MCP parse without `timeout_s`": f"{tools.DEFAULT_TIMEOUT_S} s",
    "MCP recipes resource: recipes listed": str(resources.MAX_RECIPES),
    "MCP recipes resource: columns per recipe": str(resources.MAX_COLUMNS),
    "MCP recipes resource: label length": f"{MAX_CELL_CHARS} chars",
    "`make test all` CPU time": f"{test_suite_budget.CPU_BUDGET_SECONDS} s",
    "`make test all` wall ceiling": f"{test_suite_budget.WALL_CEILING_SECONDS} s",
    "`ocr-reader --help` wall time": f"{test_limits.CLI_HELP_SECONDS} s",
    "Model-free parse, one file": f"{test_limits.PARSE_SECONDS} s",
    "Model-free parse median, each corpus file": f"{bench.BUDGET_MS} ms",
    "Peak memory, repeated parses": f"{test_limits.PEAK_RSS_MB} MB",
    "Default model": f"`{CFG.model}`",
    "Model context": str(CFG.num_ctx),
    "Image call read timeout": f"{CFG.model_timeout_s} s",
    "Parallel model calls": str(CFG.max_concurrent_model_calls),
    "Max file bytes": str(CFG.max_bytes),
    "Low-dpi floor": str(input_quality.LOW_DPI_FLOOR),
    "Sharpness floor": str(input_quality.MIN_SHARPNESS),
    "Contrast floor": str(input_quality.MIN_CONTRAST),
    "Worker job limit, default": f"{worker.DEFAULT_TIMEOUT_S} s",
    "Worker job limit, most": f"{worker.MAX_TIMEOUT_S} s",
    "Worker frame header": str(frames.MAX_HEADER_BYTES),
    "Sidecar frame header": str(sidecar_frames.DEFAULT_MAX_HEADER_BYTES),
    "Sidecar frame payload": str(sidecar_frames.DEFAULT_MAX_PAYLOAD_BYTES),
    "Sidecar socket mode": f"`{sidecar_serve.SOCKET_MODE:04o}`",
    "Sidecar model calls at once": str(SidecarSettings().max_concurrent_model_calls),
    "Sidecar call wait past the job time left": f"{sidecar_link.MARGIN_S} s",
    "Worker files per process": str(worker.MAX_JOBS),
    "Runs other processes may add": str(sqlite.MAX_ADDED_RUNS),
    "Worker run record size": str(routes.MAX_RUN_BYTES),
    "Container jobs kept": str(capped.MAX_JOBS),
    "Container log retention": f"{container.RETENTION_DAYS} days",
    "Log and run page sizes": ", ".join(map(str, queries.PAGE_SIZES)),
    "Dashboard query time": f"{queries.QUERY_SECONDS} s",
    "Job counts as stalled after": f"{progress.STALLED_S} s",
    "Dashboard action body": str(dashboard.MAX_BODY),
    "Inspector status age": f"{inspector.STATUS_MAX_AGE_S} s",
    "Progress page refresh": f"{int(REFRESH_MS) / 1000:g} s",
    "Server stop grace": f"{servers.STOP_GRACE} s",
    "Model endpoint host": ", ".join(f"`{h}`" for h in CFG.allowed_model_hosts),
    "Server bind address": f"`{servers.HOST}`",
}


def rows() -> list[tuple[str, str, str]]:
    found = []
    for line in DOC.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 3 and cells[2].startswith(("`tests/", "`src/", "`.claude/skills/", "`docker/")):
            found.append((cells[0], cells[1], cells[2].strip("`")))
    return found


ROWS = rows()


@pytest.mark.req("REQ-28")
def test_doc_has_limit_and_access_rows() -> None:
    assert len(ROWS) >= 25


@pytest.mark.req("REQ-28")
@pytest.mark.parametrize(("label", "value", "ref"), ROWS, ids=[r[0] for r in ROWS])
def test_row_names_a_real_test(label: str, value: str, ref: str) -> None:
    path, _, name = ref.partition("::")
    source = ROOT / path
    assert source.is_file(), f"{label}: no file {path}"
    assert re.search(rf"^def {re.escape(name)}\(", source.read_text(encoding="utf-8"), re.M), f"{label}: no {ref}"


@pytest.mark.req("REQ-28")
@pytest.mark.parametrize("label", sorted(VALUES))
def test_row_value_matches_the_code(label: str) -> None:
    by_label = {r[0]: r[1] for r in ROWS}
    assert label in by_label, f"docs/limits.md has no row {label!r}"
    assert by_label[label] == VALUES[label]


@pytest.mark.req("REQ-28")
def test_no_history_notes() -> None:
    assert not (ROOT / "docs" / "history").exists(), "record a limit in docs/limits.md and a test, not a history note"
