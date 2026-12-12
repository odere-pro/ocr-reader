# pii-scan: synthetic
"""Per-row provenance in the report, and masked model I/O saved on failed runs for offline replay."""

from __future__ import annotations

import json

import pytest

from adapters.models.replay import ReplayLanguageModel, ReplayOCR
from adapters.store.fs import FsArtifactStore
from application.provenance import mask_sensitive
from application.settings import EngineSettings
from domain.errors import ModelCallFailed, spec_for
from domain.report import StatementReport

from .test_use_case import GOOD_MD, GOOD_RECIPE, INVALID_RECIPE, FakeLLM, FakeOCR, _png, hb_csv, odd_csv, req, service

KEEP_ALL = EngineSettings(model="vis", keep_files="always")
IBAN = "SE4550000000058398257466"
BAD_MD = "Konto " + IBAN + " ref 1234567890123\n\n| Foo | Bar |\n|---|---|\n| x | y |\n"


@pytest.mark.req("REQ-12")
def test_old_report_without_provenance_fields_still_loads():
    old = {"transactions": [{"transaction_id": "a", "booking_date": "2026-01-01", "description": "d", "amount": "1"}]}
    tx = StatementReport.model_validate(old).transactions[0]
    assert tx.source_page is None
    assert tx.source_row is None
    assert tx.extraction_method is None
    assert tx.source is None


@pytest.mark.req("REQ-12")
def test_rows_carry_page_row_and_method_for_sheet():
    r = service()[0].parse(req(*hb_csv()))
    tx = r.report.transactions
    assert tx
    assert all(t.extraction_method == "sheet" and t.source_page == 1 for t in tx)
    assert {t.source for t in tx} == {"code"}
    rows = [t.source_row for t in tx]
    assert all(r is not None for r in rows)
    assert rows == sorted(r for r in rows if r is not None)
    assert tx[0].source_row


@pytest.mark.req("REQ-12")
def test_rows_carry_method_ocr():
    r = service(FakeOCR([GOOD_MD]))[0].parse(req("p.png", _png()))
    assert r.report.transactions
    assert {t.extraction_method for t in r.report.transactions} == {"ocr"}


@pytest.mark.req("REQ-33")
def test_rows_a_model_read_are_labelled_ai():
    """A row read by the vision model carries ``source="ai"`` in the report (AI Act Art 50)."""
    r = service(FakeOCR([GOOD_MD]))[0].parse(req("p.png", _png()))
    assert r.report.transactions
    assert {t.source for t in r.report.transactions} == {"ai"}
    assert r.report.schema_version == "3.1"


@pytest.mark.req("REQ-24")
def test_mask_sensitive():
    out = mask_sensitive(f"{IBAN} and 12345678 and 123456789 and 1 234,50")
    assert IBAN not in out
    assert "123456789" not in out
    assert "12345678 " in out
    assert "1 234,50" in out


@pytest.mark.req("REQ-24")
def test_mask_sensitive_cards_and_dashed_personnummer():
    out = mask_sensitive("pnr 121212-1212 och 19121212-1212 kort 4111 1111 1111 1111 ok 1 234,50")
    assert "9874" not in out
    assert "4111" not in out
    assert "1 234,50" in out


@pytest.mark.req("REQ-11")
def test_failed_run_saves_masked_model_io_replayable(tmp_path):
    ocr = FakeOCR([BAD_MD])
    svc, _, _ = service(ocr)
    svc.store = FsArtifactStore(tmp_path)
    r = svc.parse(req("p.png", _png(), keep_debug=False, use_agents=False))
    assert r.metadata.status == "failed"
    job = tmp_path / r.job_id
    text = (job / "debug" / "page-001.md").read_text()
    assert IBAN not in text
    assert "1234567890123" not in text
    assert "| Foo | Bar |" in text
    replay = ReplayOCR.from_job(job)
    again = service(replay)[0].parse(req("p.png", _png(), use_agents=False, use_cache=False))
    assert again.metadata.status == "failed"
    assert again.metadata.models.used == ["replay"]


@pytest.mark.req("REQ-14")
def test_successful_run_debug_is_not_masked(tmp_path):
    svc, _, _ = service(FakeOCR([GOOD_MD]), settings=KEEP_ALL)
    svc.store = FsArtifactStore(tmp_path)
    r = svc.parse(req("p.png", _png()))
    assert (tmp_path / r.job_id / "debug" / "page-001.md").read_text() == GOOD_MD


@pytest.mark.req("REQ-05")
def test_reread_page_rows_are_stamped_with_the_model_method():
    """Text page, re-read by the vision model."""
    from .test_use_case import WRONG_MD, statement_pdf

    svc = service(FakeOCR([GOOD_MD]))[0]
    r = svc.parse(req("s.pdf", statement_pdf(md=WRONG_MD)))
    assert r.report.transactions
    assert r.metadata.extraction[0].method == "ocr+text_layer"
    assert r.metadata.extraction[0].model == "vis"
    assert r.metadata.extraction[0].attempts == 2
    assert {t.extraction_method for t in r.report.transactions} == {"ocr+text_layer"}
    assert {t.source for t in r.report.transactions} == {"ai"}


@pytest.mark.req("REQ-11")
def test_balance_verified_per_row_and_old_reports_load():
    from .test_domain import _norm

    header = ["Reskontradatum", "Text", "Belopp", "Saldo"]
    rows = [
        ["2026-09-28", "A", "-1,00", "99,00"],
        ["2026-09-29", "B", "-1,00", "98,00"],
        ["2026-09-30", "C", "-1,00", "90,00"],
    ]
    tx = _norm(header, rows).transactions
    assert [t.balance_verified for t in tx] == [None, True, False]
    old = {"transactions": [{"transaction_id": "a", "booking_date": "2026-01-01", "description": "d", "amount": "1"}]}
    assert StatementReport.model_validate(old).transactions[0].balance_verified is None


PREAMBLE = ("Kontoutdrag", f"Konto {IBAN}", "Kort 4111 1111 1111 1111")


def _agent_failure(tmp_path, llm):
    svc, _, _ = service(llm=llm)
    svc.store = FsArtifactStore(tmp_path)
    r = svc.parse(req("odd.csv", odd_csv(preamble=PREAMBLE), keep_debug=False))
    assert r.metadata.status == "failed"
    return r, tmp_path / r.job_id


@pytest.mark.req("REQ-11")
def test_failed_run_saves_masked_agent_io_and_replays_it(tmp_path):

    llm = FakeLLM([INVALID_RECIPE | {"note": f"seen {IBAN} and 123456789012"}])
    r, job = _agent_failure(tmp_path, llm)
    files = sorted((job / "debug").glob("agent-*.json"))
    assert [f.name for f in files] == ["agent-01.json", "agent-02.json", "agent-03.json"]
    saved = json.loads(files[0].read_text())
    assert saved["call"] == "draft_recipe"
    assert saved["prompt"]
    assert saved["system"]
    assert saved["response"]["targets"] == INVALID_RECIPE["targets"]
    text = "".join(f.read_text() for f in files)
    assert IBAN not in text
    assert "123456789012" not in text
    assert "4111 1111" not in text

    replay = ReplayLanguageModel.from_job(job)
    again = service(llm=replay)[0].parse(req("odd.csv", odd_csv(preamble=PREAMBLE), use_cache=False))
    assert again.metadata.status == "failed"
    assert again.metadata.error_code == r.metadata.error_code
    outcomes = [a.outcome for a in again.metadata.agent_actions]
    assert outcomes == [a.outcome for a in r.metadata.agent_actions]
    assert not replay.calls


@pytest.mark.req("REQ-11")
def test_agent_model_error_is_saved_and_replayed(tmp_path):
    r, job = _agent_failure(tmp_path, FakeLLM([ModelCallFailed("invalid JSON")]))
    replay = ReplayLanguageModel.from_job(job)
    assert replay.calls
    assert "invalid JSON" in replay.calls[0]["error"]
    again = service(llm=replay)[0].parse(req("odd.csv", odd_csv(preamble=PREAMBLE), use_cache=False))
    assert [a.outcome for a in again.metadata.agent_actions] == [a.outcome for a in r.metadata.agent_actions]


@pytest.mark.req("REQ-11")
def test_replay_language_model_without_a_saved_answer_fails_cleanly():
    with pytest.raises(ModelCallFailed):
        ReplayLanguageModel([]).complete_json(model="m", system="s", prompt="p", schema={})


@pytest.mark.req("REQ-14")
def test_successful_run_keeps_agent_io_only_with_keep_debug(tmp_path):
    svc, _, _ = service(llm=FakeLLM([GOOD_RECIPE]), settings=KEEP_ALL)
    svc.store = FsArtifactStore(tmp_path)
    r = svc.parse(req("odd.csv", odd_csv()))
    assert r.metadata.status == "ok"
    assert (tmp_path / r.job_id / "debug" / "agent-01.json").exists()
    svc, _, _ = service(llm=FakeLLM([GOOD_RECIPE]), settings=KEEP_ALL)
    svc.store = FsArtifactStore(tmp_path / "quiet")
    r = svc.parse(req("odd.csv", odd_csv(), keep_debug=False))
    assert r.metadata.status == "ok"
    assert not (tmp_path / "quiet" / r.job_id / "debug").exists()


@pytest.mark.req("REQ-11")
def test_cli_rebuild_replays_saved_agent_io_offline(tmp_path):
    from typer.testing import CliRunner

    from adapters.cli import app
    from security import network_guard_active, uninstall_network_guard

    first, job = _agent_failure(tmp_path / "out", FakeLLM([INVALID_RECIPE]))
    cfg = tmp_path / "c.toml"
    cfg.write_text(f'recipes_dir = "{tmp_path / "recipes"}"\nrecord_runs = false\n')
    guarded = network_guard_active()
    try:
        result = CliRunner().invoke(app, ["rebuild", str(job), "--out", str(tmp_path / "again"), "-c", str(cfg)])
    finally:
        if not guarded:
            uninstall_network_guard()
    assert result.exit_code == spec_for(first.metadata.error_code).exit_code != 0, result.output
    assert "failed" in result.output
    rebuilt = next((tmp_path / "again").glob("*/debug/agent-03.json"))
    assert rebuilt.exists()


class _FailingCsvStore(FsArtifactStore):
    def save_text(self, job_id, name, text):
        if name == "parsed.csv":
            raise OSError("disk full")
        return super().save_text(job_id, name, text)


@pytest.mark.req("REQ-24")
def test_a_job_that_misses_its_debug_write_does_not_leak_prompts_into_the_next_job(tmp_path):
    """Same thread, another service; known header, so no model call of its own."""
    svc, _, _ = service(llm=FakeLLM([GOOD_RECIPE]))
    svc.store = _FailingCsvStore(tmp_path / "one")
    first = svc.parse(req("odd.csv", odd_csv(preamble=PREAMBLE)))
    assert first.metadata.error_code == "storage_error"
    assert first.metadata.agent_actions
    other, _, _ = service()
    other.store = FsArtifactStore(tmp_path / "two")
    second = other.parse(req(*hb_csv()))
    assert not second.metadata.agent_actions
    assert not list((tmp_path / "two" / second.job_id).glob("debug/agent-*.json"))


@pytest.mark.req("REQ-24")
def test_direct_agent_calls_outside_a_job_do_not_leak_into_a_job(tmp_path):
    from application.agents import DraftInput, draft_recipe

    draft_recipe(FakeLLM([GOOD_RECIPE]), "m", DraftInput(kind="csv", header=["a", "b"], rows=[["1", "2"]]))
    svc, _, _ = service()
    svc.store = FsArtifactStore(tmp_path)
    r = svc.parse(req(*hb_csv()))
    assert not list((tmp_path / r.job_id).glob("debug/agent-*.json"))
