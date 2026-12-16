from __future__ import annotations

import json
from pathlib import Path

import pytest

from .synthetic_digests import CORPUS, DIGESTS, MANIFEST, ROOT, inputs, sha256


def _listed() -> dict[str, str]:
    return json.loads(DIGESTS.read_text(encoding="utf-8"))["files"]


@pytest.mark.req("REQ-29")
def test_each_corpus_digest_matches_the_file_bytes():
    files = json.loads(MANIFEST.read_text(encoding="utf-8"))["files"]
    assert {n: e["sha256"] for n, e in files.items()} == {n: sha256(CORPUS / n) for n in files}


@pytest.mark.req("REQ-29")
def test_each_listed_digest_matches_the_file_bytes():
    listed = _listed()
    assert listed == {name: sha256(ROOT / name) for name in listed}


@pytest.mark.req("REQ-29")
def test_every_cassette_and_sample_file_is_listed():
    assert set(_listed()) == inputs()


@pytest.mark.req("REQ-29")
def test_a_changed_byte_breaks_its_digest(tmp_path: Path):
    name, digest = sorted(_listed().items())[0]
    copy = tmp_path / "copy"
    copy.write_bytes((ROOT / name).read_bytes() + b"\0")
    assert sha256(copy) != digest
