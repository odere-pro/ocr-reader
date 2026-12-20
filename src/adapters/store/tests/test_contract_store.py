from __future__ import annotations

from pathlib import Path

import pytest

from adapters.store.fs import FsArtifactStore
from adapters.store.memory import MemoryArtifactStore
from application.ports import ArtifactStore
from application.ports.fakes import FakeArtifactStore

pytestmark = pytest.mark.req("REQ-28")

CONTRACTS = ("ArtifactReader", "ArtifactWriter", "RunArchive", "ArtifactStore")
JOB = "0123456789abcdef"


@pytest.fixture(params=["fake", "memory", "fs"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> ArtifactStore:
    made = {"fake": FakeArtifactStore, "memory": MemoryArtifactStore, "fs": lambda: FsArtifactStore(tmp_path)}
    return made[request.param]()


def test_a_saved_text_loads_back_and_marks_the_job(store: ArtifactStore) -> None:
    assert store.find_job(JOB + "0" * 48) is None
    assert store.load_text(JOB, "report.json") is None
    assert isinstance(store.save_text(JOB, "metadata.json", "{}"), str)
    loaded = store.load_text(JOB, "metadata.json")
    assert loaded is not None
    assert loaded[0] == "{}"
    assert store.find_job(JOB + "0" * 48) == JOB


def test_discard_keeps_the_named_files_and_append_run_takes_a_record(store: ArtifactStore) -> None:
    store.save_bytes(JOB, "debug/page-1.md", b"x")
    store.save_text(JOB, "debug/keep.md", "y")
    store.discard(JOB, ["debug"], keep={"debug/keep.md"})
    assert store.load_text(JOB, "debug/page-1.md") is None
    assert store.load_text(JOB, "debug/keep.md") is not None
    store.append_run({"job_id": JOB})
