"""The committed synthetic corpus in tests/corpus: every file has ``<name>.truth.csv`` beside it."""

from __future__ import annotations

import csv
import io
from pathlib import Path

CORPUS = Path(__file__).resolve().parent / "corpus"


def corpus_file(name: str) -> tuple[str, bytes]:
    return name, (CORPUS / name).read_bytes()


def truth(name: str) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO((CORPUS / f"{name}.truth.csv").read_text(encoding="utf-8"))))
