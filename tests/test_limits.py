"""System limits measured on the dev MacBook Pro M1, kept as tests. docs/limits.md lists each one."""

from __future__ import annotations

import json
import subprocess
import sys
import time
import tomllib
from pathlib import Path

import pytest

from domain import input_quality
from ocr_reader import ReaderConfig
from security import is_loopback_host

from .corpus_files import CORPUS
from .test_bank_file_report import ForbiddenModel
from .test_use_case import req, service

ROOT = Path(__file__).resolve().parent.parent

CLI_HELP_SECONDS = 3.0
"""Measured 0.21 s median."""
PARSE_SECONDS = 1.0
"""One model-free parse in process; measured 10-16 ms, PDF text layer 87-139 ms."""
PEAK_RSS_MB = 300
"""Build_service plus repeated parses; measured 51 MB idle, 111 MB peak after 294
parses.
"""
STRUCTURED = sorted(
    p.name
    for p in CORPUS.iterdir()
    if (".truth." not in p.name and p.suffix in {".csv", ".txt", ".xls", ".xlsx", ".ods"}) or p.name == "digital.pdf"
)


@pytest.mark.req("REQ-27")
@pytest.mark.timing
def test_cli_help_starts_within_budget() -> None:
    code = "import sys; sys.argv = ['ocr-reader', '--help']; from adapters.cli.app import main; main()"
    start = time.perf_counter()
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)  # noqa: S603
    elapsed = time.perf_counter() - start
    assert done.returncode == 0, done.stderr
    assert elapsed < CLI_HELP_SECONDS, f"ocr-reader --help took {elapsed:.2f}s"


@pytest.mark.req("REQ-27")
def test_structured_corpus_is_listed() -> None:
    assert len(STRUCTURED) >= 10


@pytest.mark.req("REQ-27")
@pytest.mark.timing
@pytest.mark.parametrize("name", STRUCTURED)
def test_structured_file_parses_with_no_model_within_budget(name: str) -> None:
    """Warm imports and caches."""
    svc, _, _ = service(ForbiddenModel(), ForbiddenModel())
    data = (CORPUS / name).read_bytes()
    svc.parse(req(name, data))
    start = time.perf_counter()
    result = svc.parse(req(name, data))
    elapsed = time.perf_counter() - start
    assert result.metadata.models.calls == 0
    assert result.ok, result.metadata.error_code
    assert elapsed < PARSE_SECONDS, f"{name}: {elapsed:.3f}s"


MEMORY_PROBE = """
import json, resource, sys
from pathlib import Path
from ocr_reader import ReaderConfig
from wiring import build_service
from tests.test_use_case import req
out, names = Path(sys.argv[1]), sys.argv[2:]
cfg = ReaderConfig(out_dir=out, recipes_dir=out / "recipes", learn_recipes=False, verify_model_server=False)
with build_service(cfg) as svc:
    for _ in range(10):
        for name in names:
            svc.parse(req(name, (Path("tests/corpus") / name).read_bytes()))
rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
print(json.dumps(rss / (1024 * 1024) if sys.platform == "darwin" else rss / 1024))
"""


@pytest.mark.req("REQ-27")
@pytest.mark.slow
def test_peak_memory_stays_under_budget(tmp_path: Path) -> None:
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-c", MEMORY_PROBE, str(tmp_path), *STRUCTURED],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr[-2000:]
    peak_mb = json.loads(done.stdout.strip().splitlines()[-1])
    assert peak_mb < PEAK_RSS_MB, f"peak RSS {peak_mb:.0f} MB"


@pytest.mark.req("REQ-27")
def test_m1_budget_defaults() -> None:
    """Docs/limits.md: an M1 needs up to 300 s for a page, more under load."""
    cfg = ReaderConfig()
    assert cfg.model == "qwen3.5:latest"
    assert cfg.num_ctx == 8192
    assert cfg.max_concurrent_model_calls == 1
    assert cfg.max_bytes == 50 * 1024 * 1024
    assert cfg.model_timeout_s >= 2 * 300


@pytest.mark.req("REQ-28")
def test_complexity_limit_is_enforced_by_ruff() -> None:
    lint = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["ruff"]["lint"]
    assert "C901" in lint["select"]
    assert lint["mccabe"]["max-complexity"] == 10


@pytest.mark.req("REQ-06")
def test_input_quality_floors() -> None:
    assert input_quality.LOW_DPI_FLOOR == 120
    assert input_quality.MIN_SHARPNESS == 0.3
    assert input_quality.MIN_CONTRAST == 140


@pytest.mark.req("REQ-23")
def test_default_model_hosts_are_loopback_only() -> None:
    hosts = ReaderConfig().allowed_model_hosts
    assert set(hosts) == {"127.0.0.1", "::1", "localhost"}
    assert all(is_loopback_host(h) for h in hosts)
