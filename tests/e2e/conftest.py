"""Model e2e fixtures: run the real Ollama model once per session, one file at a time."""

from __future__ import annotations

import json
import subprocess
import tempfile
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from adapters.models.replay import record_cassette

ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / "tests" / "corpus"
REPORT = ROOT / "out" / "model-run.md"
MODEL = "qwen3.5:latest"
MAX_WORKERS = 1
"""One Ollama: two processes would queue while the read clock runs."""
MODEL_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".pdf"}
MODEL_FREE = {"digital.pdf", "protected.pdf"}
"""Text layer / no truth: no model call."""
DEGRADED = {
    "scan_100dpi.pdf",
    "scan_multi.tiff",
    "photo_800px.jpg",
    "photo_exif3.jpg",
    "photo_exif6.jpg",
    "photo_exif8.jpg",
    "scan_blur.pdf",
    "scan_jpeg_q30.pdf",
    "scan_skew.pdf",
    "scan_lowcontrast.pdf",
    "mixed_digital_scan.pdf",
}
"""Files below LOW_DPI_FLOOR (120 dpi, domain/input_quality.py) or damaged on purpose.

A 100 dpi scan and an 800 px photo (about 68 dpi) belong here. Another list shares this one.
"""


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--record-cassettes", action="store_true", help="save model I/O under tests/cassettes/")


def model_files() -> list[Path]:
    return sorted(
        p
        for p in CORPUS.iterdir()
        if p.suffix.lower() in MODEL_SUFFIXES and p.name not in MODEL_FREE and Path(f"{p}.truth.csv").exists()
    )


def ollama_problem() -> str | None:
    """Why the suite cannot run, or None when Ollama is up with the model. Only a truly missing Ollama/model skips."""
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=3) as r:
            names = {m["name"] for m in json.load(r).get("models", [])}
    except Exception as exc:
        return f"Ollama is not reachable ({exc})"
    return None if MODEL in names else f"{MODEL} is not pulled"


def run_one(path: Path, record: bool) -> dict[str, Any]:
    """A cassette is recorded from a verified run's debug files. No metadata: the CLI
    crashed before writing a job.
    """
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        config = out / "config.toml"
        config.write_text('keep_files = "always"\n')
        t0 = time.monotonic()
        argv = [
            "uv", "run", "ocr-reader", "parse", str(path), "--out", str(out), "--model", MODEL,
            "--expected", f"{path}.truth.csv", "--no-agents", "--no-learn",
            "--config", str(config),
        ]  # fmt: skip
        proc = subprocess.run(argv, capture_output=True, text=True, cwd=ROOT)  # noqa: S603  # fixed argv, no shell
        seconds = time.monotonic() - t0
        metas = sorted(out.glob("*/metadata.json"))
        meta = json.loads(metas[-1].read_text()) if metas else {}
        if record and metas:
            record_cassette(metas[-1].parent, ROOT / "tests" / "cassettes" / path.name)
    first_err = next((ln for ln in proc.stderr.splitlines() if ln.strip()), "no metadata written")
    q = meta.get("quality") or {}
    d = q.get("accuracy_details") or {}
    expected = d.get("expected_rows") or 0
    return {
        "file": path.name,
        "exit": proc.returncode,
        "status": meta.get("status") or "error",
        "error": None if meta else first_err,
        "rows_expected": expected,
        "rows_exact": d.get("exact_rows", 0),
        "row_accuracy": (d.get("exact_rows", 0) / expected) if expected else 0.0,
        "cell_accuracy": q.get("accuracy"),
        "seconds": seconds,
        "degraded": path.name in DEGRADED,
        "mismatches": d.get("mismatches", []),
        "stderr": proc.stderr[-500:],
    }


def silent_error(r: dict[str, Any]) -> bool:
    wrong = r["rows_exact"] < r["rows_expected"] or r["rows_expected"] == 0
    return wrong and r["status"] != "needs_review"


def run_failed(r: dict[str, Any]) -> bool:
    """A run that produced no verified reading: loud, but still fails both tests."""
    return r["status"] in ("failed", "error")


def report_flag(r: dict[str, Any]) -> str:
    if run_failed(r):
        return "failed: " + (r.get("error") or r["status"]).replace("|", "/")[:120]
    return "YES" if silent_error(r) else "no"


def write_report(results: list[dict[str, Any]]) -> None:
    lines = [
        "# Model run (latest)",
        "",
        f"Real `{MODEL}` over the model-path corpus. Row accuracy = exactly matching rows / truth rows.",
        "Written by `make test-model`; overwritten each run.",
        "Silent error = any wrong row while status is not `needs_review`.",
        "`failed` = status `failed` or `error` (no metadata; first stderr line shown): loud, still fails both tests.",
        "",
        "| file | group | status | row accuracy | cell accuracy | seconds | silent error |",
        "|---|---|---|---:|---:|---:|---|",
    ]
    for r in results:
        cell = f"{r['cell_accuracy']:.4f}" if r["cell_accuracy"] is not None else "n/a"
        lines.append(
            f"| {r['file']} | {'degraded' if r['degraded'] else 'clean'} | {r['status']} | {r['row_accuracy']:.1%} "
            f"| {cell} | {r['seconds']:.0f} | {report_flag(r)} |"
        )
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


@pytest.fixture(scope="session")
def model_results(request: pytest.FixtureRequest) -> dict[str, dict[str, Any]]:
    problem = ollama_problem()
    if problem:
        pytest.skip(problem)
    record = bool(request.config.getoption("--record-cassettes"))
    files = model_files()
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        results = list(pool.map(lambda p: run_one(p, record), files))
    write_report(results)
    return {r["file"]: r for r in results}
