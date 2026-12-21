from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Callable, Sequence

from devkit_evals.calls import Traced
from devkit_evals.cases import Case, load_cases

from adapters.models.prompts import prompt_set_hash
from adapters.models.replay import StaleCassette, require_current
from evaltask.record import REPLAY, wanted
from evaltask.task import ROOT, parse_case

Parse = Callable[[Case, str], Traced]


def _line(case: Case, out: object) -> str:
    status = out.get("status") if isinstance(out, dict) else None
    rows = len(out.get("rows") or []) if isinstance(out, dict) else 0
    return f"{case.id}: {status}, {rows} rows"


def _record(case: Case, model: str) -> Traced:
    return parse_case(case, model, record=True)


def _current(case: Case) -> bool:
    try:
        require_current(ROOT / str(case.input["cassette"]), prompt_set_hash())
    except StaleCassette:
        return False
    return True


def record_all(cases: Sequence[Case], model: str, parse: Parse = _record, *, stale_only: bool = False) -> list[str]:
    lines = []
    for case in (c for c in cases if wanted(c) and not (stale_only and _current(c))):
        start = time.monotonic()
        line = _line(case, parse(case, model).output)
        print(f"{line}, {time.monotonic() - start:.0f} s", flush=True)
        lines.append(line)
    return lines


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Record the cassettes of the model cases with a real model.")
    ap.add_argument("--model", required=True)
    ap.add_argument("--stale", action="store_true", help="Record only a missing cassette or one of other prompts.")
    args = ap.parse_args(argv)
    if args.model == REPLAY:
        ap.error("record with a real model, not replay")
    record_all(load_cases(ROOT / "eval").cases, args.model, stale_only=args.stale)
    return 0


if __name__ == "__main__":
    sys.exit(main())
