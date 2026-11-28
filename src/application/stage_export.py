"""Export stage: writes a finished job's outputs to the artifact store and records the run."""

from __future__ import annotations

import json
from contextlib import nullcontext
from typing import TYPE_CHECKING, Any

from application import job_scope
from application.provenance import debug_to_store, keeps_files
from application.runs import STORE_ERRORS
from application.stage_host import StageHost
from domain.errors import JobCancelled, JobTimeout, StorageFailed, classify
from domain.export import dialect_csv, dialect_files, wide_csv
from domain.report import StatementReport

if TYPE_CHECKING:
    from application.pipeline import _Job


class ExportStage(StageHost):
    def _export(self, job: _Job, report: StatementReport, csv_text: str) -> dict[str, str]:
        """Name -> location of every stored artifact. A storage failure fails the job; its in-memory result stays."""
        lock = getattr(self.store, "lock", None)  # optional port method: one run of a job stores at a time
        try:
            with job_scope.activate(self._scope(job)), lock(job.job_id) if lock is not None else nullcontext():
                return self._write_outputs(job, report, csv_text)
        except (JobTimeout, JobCancelled) as exc:  # while another run of this job was storing: no file was touched
            self._fail(job, exc.code, str(exc))
            self._record(job, json.loads(job.meta.model_dump_json()))
            return {}
        except STORE_ERRORS as exc:
            # The message reaches API and MCP callers: type name only. The text (host paths) stays in the local log.
            self._emit(job, "store.error", error=str(exc)[:300])
            self._fail(job, StorageFailed.code, f"could not store outputs: {type(exc).__name__}")
            return {}

    def _write_outputs(self, job: _Job, report: StatementReport, csv_text: str) -> dict[str, str]:
        opts = job.request.options
        raw, debug = self._kept_files(job)
        self._unverify(job)
        discard = getattr(self.store, "discard", None)  # optional port method
        if discard is not None:  # before any output, so a later failure cannot leave an earlier run's files behind
            discard(job.job_id, ("raw", "debug"), keep={*raw, *debug})
        out = {"csv": self.store.save_text(job.job_id, "parsed.csv", csv_text)}
        out["report"] = self.store.save_text(job.job_id, "report.json", report.model_dump_json(indent=2))
        if opts.wide:
            out["wide_csv"] = self.store.save_text(job.job_id, "parsed_wide.csv", wide_csv(report, job.filename))
        for d in opts.dialects:
            for stem, account in dialect_files(d, len(report.accounts)).items():
                out[f"{stem}_csv"] = self.store.save_text(job.job_id, f"{stem}.csv", dialect_csv(report, d, account))
        for name, data in raw.items():
            out["raw"] = self.store.save_bytes(job.job_id, name, data)
        for name, text in debug.items():
            self.store.save_text(job.job_id, name, text)
        out["metadata"] = self.store.save_text(job.job_id, "metadata.json", job.meta.model_dump_json(indent=2))
        record = json.loads(job.meta.model_dump_json())
        self.store.append_run(record)
        self._record(job, record)
        return out

    def _unverify(self, job: _Job) -> None:
        """Before an earlier run's outputs are overwritten: its metadata must not vouch for a mix of two runs. The
        marker is a plain save, so it also holds in stores without ``discard``."""
        if self.store.find_job(job.meta.idempotency_key) is None:
            return
        marker = {"status": "failed", "error_code": StorageFailed.code, "error": "outputs were not completely stored"}
        self.store.save_text(job.job_id, "metadata.json", job.meta.model_copy(update=marker).model_dump_json(indent=2))

    def _kept_files(self, job: _Job) -> tuple[dict[str, bytes], dict[str, str]]:
        """The raw upload (none when nothing was loaded) and the debug files this run leaves in the job folder."""
        if not keeps_files(self.settings.keep_files, job.meta.status):
            return {}, {}
        raw = {f"raw/{job.filename}": job.data} if job.data else {}
        return raw, debug_to_store(job.debug, job.meta.status, job.request.options.keep_debug, job.agent_calls)

    def _record(self, job: _Job, record: dict[str, Any]) -> None:
        if self.recorder is None:
            return
        try:
            self.recorder.record_run(record)
        except Exception as exc:  # analytics boundary (e.g. sqlite3.Error): must never fail a job
            err = classify(exc)
            self._emit(job, "recorder.error", error_code=err.code, error=str(err)[:300])
