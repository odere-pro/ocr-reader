from __future__ import annotations

import hashlib
import json
from pathlib import Path

INDEX = "<!doctype html><title>shell</title>"
FILES = {
    "index.html": INDEX.encode(),
    "app.js": b"export {};",
    "app.css": b"body{}",
    "mono.woff2": b"wOF2",
    "LICENSE.txt": b"MIT",
}


def built(tmp_path: Path) -> Path:
    folder = tmp_path / "static"
    folder.mkdir()
    for name, body in FILES.items():
        (folder / name).write_bytes(body)
    (folder / "unlisted.js").write_text("secret")
    (tmp_path / "outside.txt").write_text("secret")
    hashes = {name: hashlib.sha256(body).hexdigest() for name, body in FILES.items()}
    (folder / "manifest.json").write_text(json.dumps({"sources": "", "files": hashes}))
    return folder
