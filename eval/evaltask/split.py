from __future__ import annotations

import hashlib
import sys
from collections.abc import Iterator, Sequence
from pathlib import Path

from devkit_evals.cases import Case, load_cases

from evaltask.task import ROOT

DIGEST_FILE = "test-files.sha256"
INPUT_KEYS = ("file", "second_file", "cassette", "answers")
EXPECTED_KEYS = ("truth", "second_truth", "report")
ABSENT = b"absent"


def _paths(case: Case) -> list[str]:
    found = [case.input.get(k) for k in INPUT_KEYS] + [case.expected.get(k) for k in EXPECTED_KEYS]
    return [str(p) for p in found if p]


def _files(root: Path, name: str) -> Iterator[tuple[str, bytes]]:
    path = root / name
    if path.is_dir():
        for item in sorted(p for p in path.rglob("*") if p.is_file()):
            yield item.relative_to(root).as_posix(), item.read_bytes()
    else:
        yield name, path.read_bytes() if path.is_file() else ABSENT


def files_digest(cases: Sequence[Case], root: Path) -> str:
    digest = hashlib.sha256()
    for case in sorted((c for c in cases if c.split == "test"), key=lambda c: c.id):
        for name in _paths(case):
            for rel, data in _files(root, name):
                digest.update(f"{case.id}\0{rel}\0".encode())
                digest.update(hashlib.sha256(data).digest())
    return digest.hexdigest()


def main(argv: Sequence[str], cases: Sequence[Case] | None = None, root: Path = ROOT) -> int:
    found = files_digest(cases if cases is not None else load_cases(root / "eval").cases, root)
    target = root / "eval" / DIGEST_FILE
    if list(argv) == ["freeze"]:
        target.write_text(found + "\n", encoding="utf-8")
        print(f"eval/{DIGEST_FILE}: wrote {found}")
        return 0
    frozen = target.read_text(encoding="utf-8").strip() if target.is_file() else ""
    print(f"eval/{DIGEST_FILE}: OK" if found == frozen else f"eval/{DIGEST_FILE}: FAILED {found}")
    return int(found != frozen)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
