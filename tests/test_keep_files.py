"""``keep_files``: which runs leave the raw upload and the debug files in the job folder."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from adapters.cli import app
from adapters.store.fs import FsArtifactStore
from adapters.store.memory import MemoryArtifactStore
from application.settings import EngineSettings, KeepFiles
from domain.errors import spec_for
from ocr_reader import ReaderConfig, build_service
from security import network_guard_active, uninstall_network_guard

from .test_provenance import BAD_MD, IBAN
from .test_use_case import GOOD_MD, WRONG_MD, FakeOCR, _png, hb_csv, req, service

ALWAYS_WRITTEN = ["metadata.json", "parsed.csv", "report.json"]


DEFAULT = EngineSettings().keep_files


def _run(root: Path, keep: KeepFiles, md: str, name: str = "p.png", **opts):
    settings = EngineSettings(model="vis", keep_files=keep)
    svc, _, _ = service(FakeOCR([md]), settings=settings)
    svc.store = FsArtifactStore(root)
    return svc.parse(req(name, _png((2000, 2000)), use_agents=False, **opts))


def _files(root: Path, job_id: str) -> list[str]:
    job = root / job_id
    return sorted(p.relative_to(job).as_posix() for p in job.rglob("*") if p.is_file())


@pytest.mark.req("REQ-14")
@pytest.mark.parametrize(
    ("keep", "md", "status", "kept"),
    [
        (DEFAULT, GOOD_MD, "ok", False),
        (DEFAULT, WRONG_MD, "needs_review", True),
        (DEFAULT, BAD_MD, "failed", True),
        ("always", GOOD_MD, "ok", True),
        ("never", WRONG_MD, "needs_review", False),
        ("never", BAD_MD, "failed", False),
    ],
)
def test_kept_files_follow_the_setting_and_the_status(tmp_path, keep, md, status, kept):
    r = _run(tmp_path, keep, md)
    assert r.metadata.status == status
    files = _files(tmp_path, r.job_id)
    assert set(ALWAYS_WRITTEN) <= set(files)
    assert ("raw/p.png" in files) is kept
    assert ("debug/page-001.md" in files) is kept
    assert ("raw" in r.artifacts) is kept
    if not kept:
        assert files == ALWAYS_WRITTEN


@pytest.mark.req("REQ-14")
def test_needs_review_debug_is_not_masked_and_failed_debug_is(tmp_path):
    review = _run(tmp_path / "a", DEFAULT, f"Konto {IBAN}\n\n{WRONG_MD}")
    assert review.metadata.status == "needs_review"
    assert IBAN in (tmp_path / "a" / review.job_id / "debug" / "page-001.md").read_text()
    failed = _run(tmp_path / "b", DEFAULT, BAD_MD)
    assert IBAN not in (tmp_path / "b" / failed.job_id / "debug" / "page-001.md").read_text()


@pytest.mark.req("REQ-14")
def test_keep_debug_off_still_drops_debug_files(tmp_path):
    r = _run(tmp_path, "always", GOOD_MD, keep_debug=False)
    assert _files(tmp_path, r.job_id) == sorted([*ALWAYS_WRITTEN, "raw/p.png"])


@pytest.mark.req("REQ-14")
def test_an_ok_run_writes_no_raw_file_at_any_time():
    saved: list[str] = []

    class Spy(MemoryArtifactStore):
        def save_bytes(self, job_id, name, data):
            saved.append(name)
            return super().save_bytes(job_id, name, data)

    svc, _, _ = service()
    svc.store = Spy()
    assert svc.parse(req(*hb_csv())).ok
    assert sorted(saved) == ALWAYS_WRITTEN


@pytest.mark.req("REQ-14")
def test_a_new_run_removes_files_an_earlier_run_of_the_job_kept(tmp_path):
    first = _run(tmp_path, "always", GOOD_MD, name="old.png")
    job = tmp_path / first.job_id
    (job / "debug" / "page-009.md").write_text("from an older reading")
    second = _run(tmp_path, "always", GOOD_MD, name="new.png")
    assert second.job_id == first.job_id
    files = _files(tmp_path, first.job_id)
    assert "raw/new.png" in files
    assert "raw/old.png" not in files
    assert "debug/page-009.md" not in files
    _run(tmp_path, DEFAULT, GOOD_MD)
    assert _files(tmp_path, first.job_id) == ALWAYS_WRITTEN


@pytest.mark.req("REQ-14")
@pytest.mark.parametrize("name", ["..", ".", "...", " . ", "/", "a/..", "x\\..", "../../..", ""])
def test_a_file_name_that_is_no_name_does_not_break_the_job_folder(tmp_path, name):
    r = _run(tmp_path, "always", GOOD_MD, name=name)
    assert (r.metadata.status, r.metadata.input.filename) == ("ok", "upload")
    assert "raw/upload" in _files(tmp_path, r.job_id)
    assert _run(tmp_path, "always", GOOD_MD).metadata.status == "ok"
    assert "raw/p.png" in _files(tmp_path, r.job_id)


@pytest.mark.req("REQ-14")
def test_a_file_name_keeps_only_its_last_part(tmp_path):
    r = _run(tmp_path, "always", GOOD_MD, name="../C:\\kund & co/p.png")
    assert r.metadata.input.filename == "p.png"
    assert _run(tmp_path, "never", GOOD_MD, name="kund & co.png").metadata.input.filename == "kund & co.png"


@pytest.mark.req("REQ-14")
def test_the_store_never_writes_a_file_where_a_folder_goes(tmp_path):
    store = FsArtifactStore(tmp_path)
    assert Path(store.save_bytes("job1", "raw/..", b"x")) == tmp_path / "job1" / "raw" / "file"
    (tmp_path / "job2").symlink_to(tmp_path / "job1")
    with pytest.raises(ValueError, match="refusing"):
        store.save_bytes("job2", "raw/a", b"x")


@pytest.mark.req("REQ-14")
def test_discard_repairs_a_job_whose_folder_is_a_file(tmp_path):
    store = FsArtifactStore(tmp_path)
    (tmp_path / "job1").mkdir()
    (tmp_path / "job1" / "raw").write_bytes(b"left by an older version")
    store.discard("job1", ("raw", "debug"), keep={"raw/a.csv"})
    assert Path(store.save_bytes("job1", "raw/a.csv", b"x")).read_bytes() == b"x"


@pytest.mark.req("REQ-14")
@pytest.mark.parametrize("target", ["job2", "../outside"])
def test_discard_follows_no_link_out_of_the_job_folder(tmp_path, target):
    root = tmp_path / "out"
    other = (root / target).resolve()
    for folder in (root / "job1" / "raw", root / "job2", other):
        folder.mkdir(parents=True, exist_ok=True)
    (other / "keep.txt").write_text("another job's file")
    (root / "job1" / "debug").symlink_to(other)
    (root / "job1" / "raw" / "link").symlink_to(other)
    FsArtifactStore(root).discard("job1", ("raw", "debug"), keep=set())
    assert (other / "keep.txt").exists()
    assert not (root / "job1" / "debug").is_symlink()
    assert not (root / "job1" / "raw" / "link").is_symlink()


@pytest.mark.req("REQ-14")
def test_memory_store_removes_files_an_earlier_run_kept():
    store = MemoryArtifactStore()
    runs: list[tuple[KeepFiles, set[str]]] = [("always", {"raw/hb_export.csv"}), ("never", set())]
    for keep, names in runs:
        svc, _, _ = service(settings=EngineSettings(model="vis", keep_files=keep))
        svc.store = store
        job_id = svc.parse(req(*hb_csv())).job_id
        kept = {n.removeprefix(f"{job_id}/") for n in store.files} - set(ALWAYS_WRITTEN)
        assert {n for n in kept if n.startswith("raw/")} == names


@pytest.mark.req("REQ-14")
def test_setting_is_not_part_of_the_job_id(tmp_path):
    settings: list[KeepFiles] = ["problems", "always", "never"]
    ids = {_run(tmp_path / k, k, GOOD_MD).job_id for k in settings}
    assert len(ids) == 1


@pytest.mark.req("REQ-14")
def test_reader_config_passes_the_setting_to_the_engine(tmp_path):
    cfg = ReaderConfig(out_dir=tmp_path, recipes_dir=tmp_path / "r", verify_model_server=False, keep_files="never")
    with build_service(cfg) as svc:
        assert svc.settings.keep_files == "never"
    assert ReaderConfig().keep_files == EngineSettings().keep_files == "problems"
    with pytest.raises(ValidationError):
        ReaderConfig.model_validate({"keep_files": "sometimes"})


def _cli(*args: str):
    guarded = network_guard_active()
    try:
        return CliRunner().invoke(app, list(args))
    finally:
        if not guarded:
            uninstall_network_guard()


def _rebuild(job: Path, out: Path, cfg: Path, exit_code: int = 0) -> str:
    """Rebuild with the default ``keep_files``: the lines of ``cfg`` only keep the test off the home directory."""
    cfg.write_text(f'recipes_dir = "{cfg.parent / "recipes"}"\nrecord_runs = false\n')
    result = _cli("rebuild", str(job), "--out", str(out), "-c", str(cfg))
    assert result.exit_code == exit_code, result.output
    return result.output


def _inputs(job: Path) -> dict[str, bytes]:
    return {p.relative_to(job).as_posix(): p.read_bytes() for d in ("raw", "debug") for p in (job / d).glob("*")}


@pytest.mark.req("REQ-14")
def test_rebuild_into_its_own_job_folder_keeps_the_raw_file(tmp_path):
    source, cfg, out = tmp_path / "s.csv", tmp_path / "c.toml", tmp_path / "out"
    source.write_bytes(hb_csv()[1])
    cfg.write_text(f'recipes_dir = "{tmp_path / "recipes"}"\nrecord_runs = false\nkeep_files = "always"\n')
    assert _cli("parse", str(source), "--no-agents", "--no-learn", "--out", str(out), "-c", str(cfg)).exit_code == 0
    job = next(out.glob("*/raw")).parent
    before = _inputs(job)
    assert set(before) == {"raw/s.csv"}
    for _ in range(2):
        assert " ok " in _rebuild(job, out, cfg)
        assert _inputs(job) == before
    assert [p.parent for p in out.glob("*/metadata.json")] == [job]


@pytest.mark.req("REQ-14")
@pytest.mark.parametrize(
    ("md", "exit_code"),
    [(GOOD_MD, 0), (WRONG_MD, 0), (BAD_MD, spec_for("no_table_found").exit_code)],
    ids=["ok", "needs_review", "failed"],
)
def test_rebuild_leaves_the_files_it_reads_as_they_are(tmp_path, md, exit_code):
    out, cfg = tmp_path / "out", tmp_path / "c.toml"
    first = _run(out, "always", GOOD_MD)
    _rebuild(out / first.job_id, out, cfg)
    rebuilt = next(p.parent for p in out.glob("*/raw") if p.parent.name != first.job_id)  # its options are its own
    assert "raw/p.png" in _inputs(rebuilt)  # an ok rebuild can be rebuilt again
    (rebuilt / "debug" / "page-001.md").write_text(f"Konto {IBAN}\n\n{md}")
    (rebuilt / "debug" / "notes.txt").write_text("kept by hand")
    before = _inputs(rebuilt)
    _rebuild(rebuilt, out, cfg, exit_code)
    assert _inputs(rebuilt) == before
    assert len(list(out.glob("*/raw"))) == 2


@pytest.mark.req("REQ-14")
def test_rebuild_never_reads_a_temp_file_a_crashed_run_left(tmp_path):
    out, cfg = tmp_path / "out", tmp_path / "c.toml"
    job = out / _run(out, "always", GOOD_MD).job_id
    (job / "raw" / ".p.png.abcdefgh.tmp").write_bytes(b"half a picture")
    assert _rebuild(job, out, cfg).startswith("p.png: ok ")
    (job / "raw" / "p.png").unlink()
    assert "keep_files" in _rebuild(job, out, cfg, exit_code=1)


@pytest.mark.req("REQ-14")
def test_rebuild_of_a_job_without_kept_files_says_so(tmp_path):
    r = _run(tmp_path, DEFAULT, GOOD_MD)
    result = _cli("rebuild", str(tmp_path / r.job_id), "--out", str(tmp_path / "again"))
    assert result.exit_code == 1
    assert "keep_files" in result.output
    assert not (tmp_path / "again").exists()
