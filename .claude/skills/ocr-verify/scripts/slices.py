from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from devkit_lints.changed_files import BaseError, git, merge_base

ROOT = Path(__file__).resolve().parents[4]
MAX_LINES = 300
RENAME = re.compile(r"\{[^{}]* => ([^{}]*)\}")


def new_path(path: str) -> str:
    if "{" in path:
        return RENAME.sub(r"\1", path).replace("//", "/")
    return path.split(" => ")[-1]


def is_production(path: str) -> bool:
    parts = Path(path).parts
    name = parts[-1]
    return parts[0] == "src" and "tests" not in parts and not name.startswith("test_") and not name.endswith("_test.py")


def commit_lines(root: Path, sha: str) -> int:
    total = 0
    for line in git(root, "show", "--numstat", "-M", "--format=", sha, "--", "src").splitlines():
        added, _deleted, path = line.split("\t", 2)
        if added.isdigit() and is_production(new_path(path)):
            total += int(added)
    return total


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fail when one commit adds over 300 production lines in src/.")
    parser.add_argument("--base", default="main")
    parser.add_argument("--report", action="store_true", help="print only, exit 0")
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args(argv)
    try:
        point = merge_base(args.root, args.base)
        shas = git(args.root, "rev-list", "--reverse", "--no-merges", f"{point}..HEAD").split()
        rows = [(sha, commit_lines(args.root, sha), git(args.root, "log", "-1", "--format=%s", sha)) for sha in shas]
    except BaseError as exc:
        print(f"slice-check: {exc}", file=sys.stderr)
        return 2
    for sha, lines, subject in rows:
        print(f"{sha[:7]} {lines}/{MAX_LINES} {subject.strip()}")
    over = [sha for sha, lines, _ in rows if lines > MAX_LINES]
    if not over:
        print(f"slice-check: ok ({len(rows)} commits)")
        return 0
    print(f"slice-check: FAIL: {len(over)} of {len(rows)} commits over {MAX_LINES} production lines")
    return 0 if args.report else 1


if __name__ == "__main__":
    sys.exit(main())
