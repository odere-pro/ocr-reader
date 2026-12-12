"""One run at a time stores a job's files; a crashed run leaves neither a held lock nor temp files behind."""

from __future__ import annotations

import errno
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

import pytest

from adapters.store import job_lock as lock_module
from adapters.store.fs import FsArtifactStore
from application import job_scope
from application.job_scope import JobScope
from application.ports import CancelToken
from domain.errors import JobCancelled, JobTimeout

from .test_use_case import hb_csv, req, service

WAIT_S = 10.0  # generous: only a hang may reach it
JOB = "0123456789abcdef"
HOLDER = """
import sys
from adapters.store.fs import FsArtifactStore
with FsArtifactStore(sys.argv[1]).lock(sys.argv[2]):
    print("held", flush=True)
    sys.stdin.read()
"""


class PausedStore(FsArtifactStore):
    """Stops its first run after the first file, until ``go`` is set; ``log`` is (thread, file) in write order."""

    def __init__(self, root: Path) -> None:
        super().__init__(root)
        self.paused, self.go = threading.Event(), threading.Event()
        self.log: list[tuple[str, str]] = []

    def save_bytes(self, job_id: str, name: str, data: bytes) -> str:
        out = super().save_bytes(job_id, name, data)
        self.log.append((threading.current_thread().name, name))
        if threading.current_thread().name == "first" and not self.paused.is_set():
            self.paused.set()
            self.go.wait(WAIT_S)
        return out


class Runs:
    """Parses of one job in named threads over one ``PausedStore``."""

    def __init__(self, root: Path) -> None:
        self.store, self.results = PausedStore(root), dict[str, Any]()

    def start(self, name: str, cancel: CancelToken | None = None, **opts: Any) -> threading.Thread:
        def run() -> None:
            svc, _, _ = service()
            svc.store = self.store
            self.results[name] = svc.parse(req(f"{name}.csv", hb_csv()[1], **opts), cancel=cancel)

        thread = threading.Thread(target=run, name=name)
        thread.start()
        return thread

    def pause_first(self, **opts: Any) -> threading.Thread:
        first = self.start("first", **opts)
        assert self.store.paused.wait(WAIT_S)
        return first


@pytest.fixture
def runs(tmp_path: Path):
    out = Runs(tmp_path)
    yield out
    out.store.go.set()


@pytest.fixture(params=["flock", "no_fcntl", "unsupported"])
def platform(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    if request.param == "no_fcntl":
        monkeypatch.setattr(lock_module, "fcntl", None)
    if request.param == "unsupported":

        def flock(fd: int, how: int) -> None:
            raise OSError(errno.ENOTSUP, "no locks on this file system")

        monkeypatch.setattr(lock_module.fcntl, "flock", flock)
    return request.param


@pytest.mark.req("REQ-22")
def test_two_runs_of_one_job_never_mix_their_files(runs: Runs, platform: str):
    first = runs.pause_first()
    second = runs.start("second")
    second.join(0.3)
    assert {thread for thread, _ in runs.store.log} == {"first"}
    runs.store.go.set()
    first.join(WAIT_S)
    second.join(WAIT_S)
    writers = [thread for thread, _ in runs.store.log]
    assert writers == sorted(writers)  # all of one run, then all of the other
    assert {r.job_id for r in runs.results.values()} == {runs.results["first"].job_id}
    assert [r.metadata.status for r in runs.results.values()] == ["ok", "ok"]
    metadata = runs.store.load_text(runs.results["first"].job_id, "metadata.json")
    csv = runs.store.load_text(runs.results["first"].job_id, "parsed.csv")
    assert metadata is not None
    assert csv is not None
    assert runs.results["second"].metadata.run_id in metadata[0]
    assert "second.csv" in csv[0]
    assert "first.csv" not in csv[0]


@pytest.mark.req("REQ-22")
def test_another_job_is_not_held_up(runs: Runs):
    runs.pause_first()
    other = runs.start("other", wide=True)  # another option: another job id
    other.join(WAIT_S)
    assert runs.results["other"].metadata.status == "ok"


@pytest.mark.req("REQ-22")
def test_a_waiting_run_stops_on_cancel_and_stores_nothing(runs: Runs, platform: str):
    first, token = runs.pause_first(), CancelToken()
    second = runs.start("second", cancel=token)
    second.join(0.2)
    assert second.is_alive()
    token.cancel()
    second.join(WAIT_S)
    r = runs.results["second"]
    assert (r.metadata.status, r.metadata.error_code, r.artifacts) == ("failed", "cancelled", {})
    assert {thread for thread, _ in runs.store.log} == {"first"}
    runs.store.go.set()
    first.join(WAIT_S)
    assert runs.results["first"].ok


@pytest.mark.req("REQ-22")
def test_a_waiting_run_stops_at_its_deadline(runs: Runs):
    runs.pause_first(timeout_s=1.5)
    second = runs.start("second", timeout_s=1.5)
    second.join(WAIT_S)
    r = runs.results["second"]
    assert (r.metadata.status, r.metadata.error_code, r.artifacts) == ("failed", "timeout", {})


@pytest.mark.req("REQ-22")
def test_reading_a_job_does_not_wait_for_a_run_that_stores_it(tmp_path: Path, runs: Runs):
    svc, _, _ = service()
    svc.store = FsArtifactStore(tmp_path)
    job_id = svc.parse(req(*hb_csv())).job_id
    runs.pause_first()
    page = svc.get_job_rows(job_id)
    assert page is not None
    assert page.total > 0


@pytest.mark.req("REQ-22")
def test_no_lock_file_is_left(tmp_path: Path):
    svc, _, _ = service()
    svc.store = FsArtifactStore(tmp_path)
    job_id = svc.parse(req(*hb_csv())).job_id
    assert sorted(p.name for p in tmp_path.iterdir()) == [job_id, "runs.jsonl"]


@pytest.mark.req("REQ-22")
def test_taking_the_lock_does_not_create_the_job_folder(tmp_path: Path):
    with FsArtifactStore(tmp_path).lock(JOB):
        assert not (tmp_path / JOB).exists()


def _holder(root: Path) -> subprocess.Popen[str]:
    process = subprocess.Popen(  # noqa: S603  # this interpreter, a fixed script
        [sys.executable, "-c", HOLDER, str(root), JOB], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
        cwd=Path(__file__).parents[1], env={"PYTHONPATH": "src"},
    )  # fmt: skip
    assert process.stdout is not None
    assert process.stdout.readline() == "held\n"
    return process


def _scope(error: Exception | None) -> JobScope:
    def check() -> None:
        if error is not None:
            raise error

    return JobScope(check=check, remaining=lambda: None)


@pytest.mark.req("REQ-22")
@pytest.mark.parametrize("error", [JobCancelled("stop"), JobTimeout("late")])
def test_a_lock_of_another_process_holds_until_it_dies(tmp_path: Path, error: Exception):
    store, process = FsArtifactStore(tmp_path), _holder(tmp_path)
    try:
        with pytest.raises(type(error)), job_scope.activate(_scope(error)), store.lock(JOB):
            pytest.fail("two holders")
    finally:
        process.kill()  # no cleanup code runs: the kernel releases it
        process.communicate()
    assert (tmp_path / f".{JOB}.lock").exists()
    with job_scope.activate(_scope(error)), store.lock(JOB):  # free: the scope is not asked
        pass
    assert list(tmp_path.iterdir()) == []


@pytest.mark.req("REQ-22")
def test_the_lock_file_is_never_a_link(tmp_path: Path):
    target = tmp_path / "other"
    target.write_text("x")
    (tmp_path / f".{JOB}.lock").symlink_to(target)
    with pytest.raises(OSError, match="symbolic links"), FsArtifactStore(tmp_path).lock(JOB):
        pytest.fail("followed the link")
    assert target.read_text() == "x"


# ------------------------------------------------------------------ what a crashed run left


def _crash_leftovers(root: Path, job_id: str) -> dict[str, Path]:
    """Files named by the store's own temp-file rule, plus look-alikes that are not its own."""
    job, outside = root / job_id, root / "outside"
    for folder in (job / "raw", job / "debug", outside, root / "fedcba9876543210"):
        folder.mkdir(parents=True, exist_ok=True)
    names = {
        "top": job / ".metadata.json.ab12_xyz.tmp",
        "raw": job / "raw" / ".p.png.abcdefgh.tmp",
        "hand": job / "debug" / ".notes.tmp",
        "visible": job / "debug" / "page-001.md.abcdefgh.tmp",
        "other_job": root / "fedcba9876543210" / ".report.json.abcdefgh.tmp",
        "outside": outside / ".report.json.abcdefgh.tmp",
    }
    for path in names.values():
        path.write_text("half")
    (job / "linked").symlink_to(outside)
    (job / "debug" / ".link.md.abcdefgh.tmp").symlink_to(outside)
    return names | {"link": job / "debug" / ".link.md.abcdefgh.tmp"}


@pytest.mark.req("REQ-22")
def test_a_new_run_removes_the_temp_files_of_a_crashed_one(tmp_path: Path):
    names = _crash_leftovers(tmp_path, JOB)
    with FsArtifactStore(tmp_path).lock(JOB):
        left = {key for key, path in names.items() if path.is_symlink() or path.exists()}
    assert left == {"hand", "visible", "other_job", "outside", "link"}


@pytest.mark.req("REQ-22")
def test_the_stores_own_temp_names_match_the_cleanup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    store = FsArtifactStore(tmp_path)
    with monkeypatch.context() as m:
        m.setattr("adapters.store.fs.os.replace", lambda a, b: (_ for _ in ()).throw(KeyboardInterrupt))
        m.setattr("adapters.store.fs.os.unlink", lambda path: None)  # killed: nothing cleans up
        with pytest.raises(KeyboardInterrupt):
            store.save_text(JOB, "raw/kvitto (1) å.txt", "half")
    assert len(list((tmp_path / JOB / "raw").iterdir())) == 1
    with store.lock(JOB):
        assert list((tmp_path / JOB / "raw").iterdir()) == []


@pytest.mark.req("REQ-22")
def test_temp_files_stay_when_other_processes_are_not_locked_out(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    names = _crash_leftovers(tmp_path, JOB)
    monkeypatch.setattr(lock_module, "fcntl", None)
    with FsArtifactStore(tmp_path).lock(JOB):
        assert names["top"].exists()


@pytest.mark.req("REQ-22")
def test_a_parse_cleans_up_after_a_crashed_run_of_the_same_job(tmp_path: Path):
    svc, _, _ = service()
    svc.store = FsArtifactStore(tmp_path)
    job_id = svc.parse(req(*hb_csv())).job_id
    left = tmp_path / job_id / ".report.json.abcdefgh.tmp"
    left.write_text("half")
    assert svc.parse(req(*hb_csv())).ok
    assert not left.exists()
