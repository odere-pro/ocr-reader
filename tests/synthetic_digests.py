from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CORPUS = ROOT / "tests" / "corpus"
MANIFEST = CORPUS / "MANIFEST.json"
DIGESTS = ROOT / "tests" / "synthetic_digests.json"
FOLDERS = ("tests/cassettes", "samples")
FOLDER_DOCS = {"AGENTS.md", "README.md", "TODO.md"}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inputs() -> set[str]:
    files = (p for folder in FOLDERS for p in (ROOT / folder).rglob("*") if p.is_file())
    return {p.relative_to(ROOT).as_posix() for p in files if p.name not in FOLDER_DOCS and p.suffix != ".py"}


def _write(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, indent=2, sort_keys=False) + "\n", encoding="utf-8")


def main() -> None:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    for name, entry in manifest["files"].items():
        entry["sha256"] = sha256(CORPUS / name)
    _write(MANIFEST, manifest)
    _write(DIGESTS, {"files": {name: sha256(ROOT / name) for name in sorted(inputs())}})


if __name__ == "__main__":
    main()
