from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Callable, Sequence

from devkit_evals.calls import Traced
from devkit_evals.cases import Case, load_cases

from evaltask.record import REPLAY, wanted
from evaltask.task import ROOT, parse_case

Parse = Callable[[Case, str], Traced]


def _line(case: Case, out: object) -> str:
    status = out.get("status") if isinstance(out, dict) else None
    rows = len(out.get("rows") or []) if isinstance(out, dict) else 0
    return f"{case.id}: {status}, {rows} rows"


def _record(case: Case, model: str) -> Traced:
    return parse_case(case, model, record=True)


def record_all(cases: Sequence[Case], model: str, parse: Parse = _record) -> list[str]:
    lines = []
    for case in (c for c in cases if wanted(c)):
        start = time.monotonic()
        line = _line(case, parse(case, model).output)
        print(f"{line}, {time.monotonic() - start:.0f} s", flush=True)
        lines.append(line)
    return lines


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Record the cassettes of the model cases with a real model.")
    ap.add_argument("--model", required=True)
    args = ap.parse_args(argv)
    if args.model == REPLAY:
        ap.error("record with a real model, not replay")
    record_all(load_cases(ROOT / "eval").cases, args.model)
    return 0


if __name__ == "__main__":
    sys.exit(main())
