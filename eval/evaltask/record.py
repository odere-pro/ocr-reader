from __future__ import annotations

import os
import shutil
from datetime import UTC, datetime
from pathlib import Path

from devkit_evals.cases import Case

from adapters.models.prompts import prompt_set_hash
from adapters.models.replay import record_cassette

REPLAY = "replay"
ROUTED = "route"


def wanted(case: Case) -> bool:
    return "model" in case.tags and not case.input.get("answers") and bool(case.input.get("cassette"))


def record_case(case: Case, model: str, out_dir: Path, digest: str, dest_root: Path) -> Path | None:
    if model == REPLAY or digest == ROUTED or not wanted(case):
        return None
    jobs = sorted(out_dir.glob("*/metadata.json"))
    if not jobs:
        return None
    dest = dest_root / str(case.input["cassette"])
    provenance = {
        "model": model,
        "model_digest": digest,
        "prompt_set": prompt_set_hash(),
        "recorded": datetime.now(UTC).date().isoformat(),
        "commit": os.environ.get("EVAL_COMMIT") or "unknown",
    }
    shutil.rmtree(dest, ignore_errors=True)
    record_cassette(jobs[0].parent, dest, provenance=provenance)
    return dest
