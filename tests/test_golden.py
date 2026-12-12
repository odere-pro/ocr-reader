"""Golden snapshots: ``parsed.csv`` and ``report.json`` (plus the normalised ``metadata.json``) for every corpus file.

Model-path files replay offline from ``tests/cassettes/<file>/debug`` (recorded with
``make test-model ARGS=--record-cassettes``); the default suite never calls a model. Run ids, timestamps, timings and
absolute paths are normalised away. ``UPDATE_GOLDEN=1 pytest tests/test_golden.py`` refreshes ``tests/golden/``.
"""

from __future__ import annotations

import difflib
import json
import os
import re
from pathlib import Path
from typing import Any

import pytest

from adapters.models.replay import ReplayLanguageModel, ReplayOCR
from ocr_reader import ParseOptions, ParseRequest, ReaderConfig, build_service

ROOT = Path(__file__).resolve().parent
CORPUS = ROOT / "corpus"
CASSETTES = ROOT / "cassettes"
GOLDEN = ROOT / "golden"
NAMES = sorted(p.name for p in CORPUS.iterdir() if p.is_file() and ".truth." not in p.name and p.suffix != ".json")
VOLATILE = re.compile(r"(^|_)(job_id|run_id|id_run|timestamp|created|finished|started|updated)(_at)?$|_at$|_s$|seconds")


def scrub(value: Any, job_dir: str) -> Any:
    if isinstance(value, dict):
        return {
            k: scrub(v, job_dir)
            for k, v in value.items()
            if not VOLATILE.search(k) and k not in {"timings", "artifacts", "environment", "trace_id"}
        }
    if isinstance(value, list):
        return [scrub(v, job_dir) for v in value]
    if isinstance(value, str):
        return value.replace(job_dir, "<job>").replace(str(ROOT.parent), "<repo>")
    return value


def render(path: Path, job_dir: Path) -> str:
    if path.suffix == ".json":
        data = scrub(json.loads(path.read_text(encoding="utf-8")), str(job_dir))
        return json.dumps(data, indent=1, ensure_ascii=False, sort_keys=True) + "\n"
    return path.read_text(encoding="utf-8")


def parse(name: str, tmp: Path) -> dict[str, str]:
    """Without a cassette, a model call fails loudly."""
    path = CORPUS / name
    cassette = CASSETTES / name
    truth = Path(f"{path}.truth.csv")
    ocr = ReplayOCR.from_job(cassette) if cassette.is_dir() else ReplayOCR({})
    llm = ReplayLanguageModel.from_job(cassette) if cassette.is_dir() else ReplayLanguageModel([])
    config = ReaderConfig(out_dir=tmp, recipes_dir=tmp / "recipes", offline_guard=True, ocr_retries=False)
    service = build_service(config, ocr=ocr, llm=llm)
    options = ParseOptions(
        use_agents=False,
        learn_recipes=False,
        use_cache=False,
        expected_csv_text=truth.read_text(encoding="utf-8-sig") if truth.exists() else None,
    )
    result = service.parse(ParseRequest(path=path, options=options, interface="cli"))
    job_dir = Path(result.artifacts["metadata"]).parent
    out = {}
    for fname in ("parsed.csv", "report.json", "metadata.json"):
        f = job_dir / fname
        out[fname] = render(f, job_dir) if f.exists() else "<not written>\n"
    return out


@pytest.mark.req("REQ-12")
@pytest.mark.parametrize("name", NAMES)
def test_golden(name: str, tmp_path: Path) -> None:
    got = parse(name, tmp_path)
    update = bool(os.environ.get("UPDATE_GOLDEN"))
    problems = []
    for fname, text in got.items():
        gold = GOLDEN / name / fname
        if update:
            gold.parent.mkdir(parents=True, exist_ok=True)
            gold.write_text(text, encoding="utf-8")
        elif not gold.exists():
            problems.append(f"{gold.relative_to(ROOT)} missing (run UPDATE_GOLDEN=1 pytest tests/test_golden.py)")
        elif gold.read_text(encoding="utf-8") != text:
            diff = difflib.unified_diff(
                gold.read_text(encoding="utf-8").splitlines(), text.splitlines(), "golden", "now", lineterm="", n=2
            )
            problems.append(f"{name}/{fname} differs:\n" + "\n".join(list(diff)[:60]))
    assert not problems, "\n\n".join(problems) + "\n(UPDATE_GOLDEN=1 pytest tests/test_golden.py refreshes)"


@pytest.mark.req("REQ-29")
def test_every_model_cassette_has_a_corpus_file() -> None:
    assert {p.name for p in CASSETTES.iterdir() if p.is_dir()} <= set(NAMES)
