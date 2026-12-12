"""QA: parse every model-free fixture that has a truth CSV and compare with it.

Fixtures come from tests/corpus (committed synthetic files); --dir points at another folder (e.g. samples/formats).

Prints one line per fixture: `<name> status=<status> accuracy=<x> rows=<n>`.
With --baseline FILE: exit 1 if any fixture is worse than the recorded line.
With --write FILE: record the current result as the baseline.
With --concurrent N: also run N parallel parses of one CSV fixture and require
identical output and no error.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

FIXTURES = Path("tests/corpus")
SKIP_SUFFIXES = {".jpg", ".jpeg", ".png", ".heic", ".webp", ".tif", ".tiff", ".pdf"}
"""Need the model."""


def parse(path: Path, out: Path) -> tuple[int, dict]:
    truth = Path(f"{path}.truth.csv")
    cmd = ["uv", "run", "ocr-reader", "parse", str(path), "--out", str(out), "--no-agents", "--no-learn"]
    if truth.exists():
        cmd += ["--expected", str(truth)]
    proc = subprocess.run(cmd, capture_output=True, text=True)  # noqa: S603  # fixed argv built above, no shell
    metas = sorted(out.glob("*/metadata.json"), key=lambda p: p.stat().st_mtime)
    meta = json.loads(metas[-1].read_text()) if metas else {}
    return proc.returncode, meta


def line(name: str, code: int, meta: dict) -> str:
    quality = meta.get("quality") or {}
    return (
        f"{name} exit={code} status={meta.get('status')} accuracy={quality.get('accuracy')} rows={quality.get('rows')}"
    )


def fixtures(root: Path = FIXTURES) -> list[Path]:
    if not root.is_dir():
        return []
    return sorted(
        p for p in root.iterdir() if Path(f"{p}.truth.csv").exists() and p.suffix.lower() not in SKIP_SUFFIXES
    )


def run_all(root: Path) -> list[str]:
    lines = []
    for path in fixtures(root):
        with tempfile.TemporaryDirectory() as tmp:
            code, meta = parse(path, Path(tmp))
            lines.append(line(path.name, code, meta))
    return lines


def concurrent(n: int, root: Path) -> list[str]:
    csvs = [p for p in fixtures(root) if p.suffix.lower() == ".csv"]
    if not csvs:
        return ["FAIL concurrent: no csv fixture"]
    target = csvs[0]
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)

        def one(_: int) -> int:
            return parse(target, out)[0]

        with ThreadPoolExecutor(max_workers=n) as pool:
            codes = list(pool.map(one, range(n)))
        parsed = {p.read_bytes() for p in out.glob("*/parsed.csv")}
    ok = set(codes) == {0} and len(parsed) == 1
    return [
        f"{'PASS' if ok else 'FAIL'} concurrent x{n} on {target.name}: exits={sorted(set(codes))} outputs={len(parsed)}"
    ]


def worse(now: str, base: str) -> bool:
    def fields(s: str) -> dict[str, str]:
        return dict(part.split("=", 1) for part in s.split()[1:])

    a, b = fields(now), fields(base)
    if b.get("accuracy") in (None, "None"):
        return a.get("exit") != b.get("exit") and a.get("exit") == "1"
    try:
        return float(a.get("accuracy") or 0) < float(b["accuracy"])
    except ValueError:
        return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--baseline", type=Path)
    ap.add_argument("--write", type=Path)
    ap.add_argument("--concurrent", type=int, default=0)
    ap.add_argument("--dir", type=Path, default=FIXTURES, help="fixture folder (default: tests/corpus)")
    args = ap.parse_args()

    lines = run_all(args.dir)
    print("\n".join(lines) or f"no fixtures with a truth CSV in {args.dir}")
    failed = False
    if args.write:
        args.write.parent.mkdir(parents=True, exist_ok=True)
        args.write.write_text("\n".join(lines) + "\n")
    if args.baseline and args.baseline.exists():
        base = {b.split()[0]: b for b in args.baseline.read_text().splitlines() if b.strip()}
        now = {entry.split()[0]: entry for entry in lines}
        for name, b in base.items():
            if name not in now:
                print(f"FAIL fixture {name}: missing from this run")
                failed = True
            elif worse(now[name], b):
                print(f"FAIL fixture {name}: was `{b}` now `{now[name]}`")
                failed = True
    if args.concurrent:
        for result in concurrent(args.concurrent, args.dir):
            print(result)
            failed = failed or result.startswith("FAIL")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
