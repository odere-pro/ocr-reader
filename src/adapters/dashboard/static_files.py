from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

STATIC = Path(__file__).parent / "static"
MANIFEST = "manifest.json"
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".woff2": "font/woff2",
}


@dataclass(frozen=True)
class StaticFile:
    body: bytes
    ctype: str


def static_files(folder: Path) -> dict[str, StaticFile]:
    manifest = folder / MANIFEST
    if not manifest.is_file():
        return {}
    names = json.loads(manifest.read_text(encoding="utf-8"))["files"]
    return {name: StaticFile((folder / name).read_bytes(), TYPES[Path(name).suffix]) for name in names}
