# pii-scan: synthetic
"""ParseStatement use case with fake ports: every path, no model server needed."""

from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from adapters.banks.toml_registry import TomlBankRegistry
from adapters.models.replay import ReplayOCR
from adapters.readers import FileReader
from adapters.recipes import MemoryRecipeStore
from adapters.store.memory import MemoryArtifactStore
from adapters.telemetry.sinks import RecordingEventSink
from application.pipeline import ParseStatementService
from application.ports import CancelToken, OCRResult, PageImage, ParseOptions, ParseRequest
from application.settings import EngineSettings
from domain.errors import ConfigurationError, ModelCallFailed, ModelUnavailable
from domain.export import standard_csv
from domain.recipe import MAX_SAMPLE_ROWS
from domain.report import StatementReport

from .corpus_files import CORPUS, corpus_file, truth

ROWS = truth("hb_export.csv")

GOOD_MD = """# Kontoutdrag

| Reskontradatum | Transaktionsdatum | Text | Belopp | Saldo |
|---|---|---|---:|---:|
| 2026-09-28 | 2026-09-28 | RÄNTA TESTLÅN | -21 304,16 | 95 695,84 |
| 2026-09-28 | 2026-09-28 | AMORTERING | -9 000,00 | 86 695,84 |
| 2026-09-29 | 2026-09-28 | TEST & GRILL DEMO | -109,00 | 86 586,84 |
"""
RAGGED_MD = GOOD_MD.replace("| -109,00 | 86 586,84 |", "| -109,00 |")
WRONG_MD = GOOD_MD.replace("-109,00", "-190,00")


@dataclass
class FakeOCR:
    """Returns scripted markdown per call; an exception in the script is raised."""

    script: list[Any]
    calls: list[tuple[int, str, int]] = field(default_factory=list)

    def transcribe(self, page: PageImage, *, model: str, repair_context: Any = None) -> OCRResult:
        self.calls.append((page.number, model, len(page.image_png)))
        item = self.script[min(len(self.calls) - 1, len(self.script) - 1)]
        if isinstance(item, Exception):
            raise item
        return OCRResult(markdown=item, model=model, seconds=0.5)


@dataclass
class FakeLLM:
    responses: list[Any]
    calls: list[dict[str, Any]] = field(default_factory=list)

    def complete_json(self, *, model: str, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        self.calls.append({"model": model, "system": system, "prompt": prompt, "schema": schema})
        item = self.responses[min(len(self.calls) - 1, len(self.responses) - 1)]
        if isinstance(item, Exception):
            raise item
        return item


class FakeClock:
    def __init__(self, step: float = 0.0) -> None:
        self.t, self.step = 0.0, step

    def __call__(self) -> float:
        self.t += self.step
        return self.t


def service(ocr=None, llm=None, *, recipes=None, monotonic=None, settings=None):
    store, events = MemoryArtifactStore(), RecordingEventSink()
    svc = ParseStatementService(
        reader=FileReader(dpi=72),
        store=store,
        banks=TomlBankRegistry(),
        ocr=ocr,
        llm=llm,
        recipes=recipes if recipes is not None else MemoryRecipeStore(),
        events=events,
        settings=settings or EngineSettings(model="vis"),
        **({"monotonic": monotonic} if monotonic else {}),
    )
    return svc, store, events


def req(name: str, data: bytes, **opts: Any) -> ParseRequest:
    return ParseRequest(data=data, filename=name, options=ParseOptions(**opts))


def hb_csv() -> tuple[str, bytes]:
    return corpus_file("hb_export.csv")


def sv(amount: str) -> str:
    """Swedish decimal comma, as in the Handelsbanken export."""
    return amount.replace(".", ",")


# ------------------------------------------------------------------ happy path: spreadsheet-like input


@pytest.mark.req("REQ-12")
def test_csv_end_to_end_outputs_metadata_and_events():
    svc, store, events = service()
    result = svc.parse(req(*hb_csv()))
    m = result.metadata
    assert result.ok
    assert m.status == "ok"
    assert m.error_code is None
    assert len(result.report.transactions) == len(ROWS)
    assert m.bank.name == "Handelsbanken"
    assert m.bank.method == "rule"
    assert m.input.file_type == "csv"
    assert m.input.delimiter == ";"
    assert len(m.input.sha256) == 64
    assert m.recipe.method == "alias"
    assert m.recipe.columns["Belopp"] == "amount"
    assert m.recipe.saved
    assert {g.name for g in m.quality.gates if not g.passed} == set()
    assert m.quality.review_reasons == []
    assert m.quality.straight_through
    assert m.quality.balance_check.pass_rate == 1.0
    assert set(m.timings.stages) == {"read", "extract", "transform"}
    assert m.models.used == []
    assert m.models.calls == 0
    assert result.csv == standard_csv(result.report, "hb_export.csv")
    files = set(store.files)
    for name in ("parsed.csv", "report.json", "metadata.json"):
        assert f"{result.job_id}/{name}" in files
    assert store.runs[-1]["job_id"] == result.job_id
    assert store.runs[-1]["quality"]["straight_through"] is True
    names = events.names()
    assert names[0] == "job.started"
    assert names[-1] == "job.finished"
    assert "bank.detected" in names


@pytest.mark.req("REQ-24")
def test_events_never_contain_document_text():
    svc, _, events = service()
    svc.parse(req(*hb_csv()))
    blob = json.dumps([f for _, f in events.events], ensure_ascii=False, default=str)
    for r in ROWS[:5]:
        assert r["description"] not in blob


@pytest.mark.req("REQ-13")
def test_idempotent_job_id_new_run_id():
    svc, _, _ = service()
    a, b = svc.parse(req(*hb_csv())), svc.parse(req(*hb_csv()))
    assert a.job_id == b.job_id
    assert a.metadata.run_id != b.metadata.run_id
    c = svc.parse(req(*hb_csv(), wide=True))
    assert c.job_id != a.job_id  # options are part of the key


@pytest.mark.req("REQ-13")
def test_accuracy_against_ground_truth(tmp_path):
    svc, _, _ = service()
    name, data = hb_csv()
    expected = (CORPUS / "hb_export.csv.truth.csv").read_text(encoding="utf-8")
    good = svc.parse(req(name, data, expected_csv_text=expected))
    assert good.metadata.quality.accuracy == 1.0
    bad = svc.parse(req(name, data, expected_csv_text=expected.replace("-400.28", "-400.82", 1)))
    assert bad.metadata.quality.accuracy is not None
    assert bad.metadata.quality.accuracy < 1.0
    assert bad.metadata.quality.accuracy_details is not None
    assert bad.metadata.quality.accuracy_details["mismatches"]
    assert good.job_id == bad.job_id  # ground truth is not part of the job key


@pytest.mark.req("REQ-13")
def test_options_take_no_file_path_for_ground_truth(tmp_path):
    assert "expected_csv" not in ParseOptions.model_fields  # Callers can never make the core read a file
    with pytest.raises(ValidationError):
        ParseOptions(expected_csv=tmp_path / "x.csv")  # pyright: ignore[reportCallIssue]  # unknown field on purpose


@pytest.mark.req("REQ-12")
def test_wide_and_dialect_outputs():
    svc, store, _ = service()
    name, data = corpus_file("statement.xlsx")
    r = svc.parse(req(name, data, wide=True, dialects=["handelsbanken"]))
    wide = store.files[f"{r.job_id}/parsed_wide.csv"].decode()
    assert "extra.Verifikationsnr" in wide.splitlines()[0]
    hb = store.files[f"{r.job_id}/handelsbanken.csv"].decode().splitlines()
    assert hb[0] == "Reskontradatum;Transaktionsdatum;Text;Belopp;Saldo;Meddelande"
    assert r.metadata.recipe.extra_columns == ["Verifikationsnr", "Kategori"]


@pytest.mark.req("REQ-12")
def test_report_port_round_trip():
    svc, _, _ = service()
    r = svc.parse(req(*hb_csv()))
    assert StatementReport.model_validate_json(r.report.model_dump_json()) == r.report


# ------------------------------------------------------------------ OCR inputs


@pytest.mark.req("REQ-04")
def test_digital_pdf_uses_text_layer_without_any_model():
    ocr = FakeOCR([GOOD_MD])
    svc, store, _ = service(ocr, FakeLLM([]), settings=EngineSettings(model="vis", keep_files="always"))
    r = svc.parse(req("s.pdf", statement_pdf()))
    m = r.metadata
    assert r.ok
    assert len(r.report.transactions) == 3
    assert ocr.calls == []
    assert m.extraction[0].method == "text"
    assert m.models.used == []
    assert m.bank.name == "Handelsbanken"
    assert m.quality.straight_through
    assert f"{r.job_id}/debug/page-001.txt" in store.files


@pytest.mark.req("REQ-05")
def test_text_page_with_balance_break_is_reread_by_vision_model():
    ocr = FakeOCR([GOOD_MD])
    svc, _, _ = service(ocr)
    r = svc.parse(req("s.pdf", statement_pdf(md=WRONG_MD)))  # the PDF itself prints a wrong amount
    assert len(ocr.calls) == 1
    assert any("balance chain or date check fails" in a.reason for a in r.metadata.agent_actions)
    assert r.metadata.quality.balance_check.breaks == 0
    assert r.report.transactions[2].amount == -109


@pytest.mark.req("REQ-05")
def test_pdf_ocr_with_text_layer_and_rule_bank_detection():
    ocr = FakeOCR([GOOD_MD])
    llm = FakeLLM([{"bank": "Handelsbanken", "country": "SE", "confidence": 0.9, "evidence": ["header"]}])
    svc, store, _ = service(ocr, llm, settings=EngineSettings(model="vis", keep_files="always"))
    # Unknown column names in the PDF: no text-layer table, so the vision model reads it (text layer as a hint).
    r = svc.parse(req("s.pdf", statement_pdf(header=("Dag", "Dag 2", "Vad", "Kronor", "Kvar"))))
    m = r.metadata
    assert r.ok
    assert len(r.report.transactions) == 3
    assert m.extraction[0].method == "ocr+text_layer"
    assert m.extraction[0].model == "vis"
    assert m.models.model == "vis"
    # The known export header is already strong evidence → rules accept, no model call needed.
    assert m.bank.name == "Handelsbanken"
    assert m.bank.method == "rule"
    assert llm.calls == []
    assert f"{r.job_id}/debug/page-001.md" in store.files
    assert f"{r.job_id}/debug/page-001.txt" in store.files
    assert m.models.used == ["vis"]


@pytest.mark.req("REQ-09")
def test_unknown_bank_goes_to_model():
    md = GOOD_MD.replace("# Kontoutdrag", "# Fiktivbanken AB\nKontoutdrag").replace("Reskontradatum", "Datum")
    ocr = FakeOCR([md])
    llm = FakeLLM([{"bank": "Fiktivbanken", "country": "SE", "confidence": 0.7, "evidence": ["name in header"]}])
    svc, _, _ = service(ocr, llm)
    r = svc.parse(req("p.png", _png()))
    assert r.metadata.bank.name == "Fiktivbanken"
    assert r.metadata.bank.method == "model"
    assert r.metadata.bank.confidence == pytest.approx(0.56)  # not in registry → discounted
    assert next(a.step for a in r.metadata.agent_actions if a.step != "ocr_cross_read") == "bank_detection"
    assert "Fiktivbanken AB" in llm.calls[0]["prompt"]
    assert "RÄNTA" not in llm.calls[0]["prompt"]


@pytest.mark.req("REQ-05")
def test_ocr_retry_on_ragged_table():
    ocr = FakeOCR([RAGGED_MD, GOOD_MD])
    svc, _, _ = service(ocr)
    r = svc.parse(req("s.pdf", statement_pdf(header=("Dag", "Dag 2", "Vad", "Kronor", "Kvar"))))
    assert [c[1] for c in ocr.calls] == ["vis", "vis"]  # second call is the higher-DPI re-read
    assert ocr.calls[1][2] > ocr.calls[0][2]
    assert r.metadata.extraction[0].attempts == 2
    assert r.metadata.agent_actions[0].step == "ocr_retry"
    assert len(r.report.transactions) == 3


@pytest.mark.req("REQ-05")
def test_image_page_failing_checks_is_reread_like_a_pdf_page():
    ocr = FakeOCR([RAGGED_MD, GOOD_MD])
    svc, _, _ = service(ocr)
    # A photo larger than max_side has a sharper bitmap, so the page is re-read
    r = svc.parse(req("p.png", _png((2500, 200))))
    m = r.metadata
    assert [c[1] for c in ocr.calls] == ["vis", "vis", "vis"]  # read, retry, 1 zoomed band
    assert m.status == "ok"
    assert any(a.step == "ocr_retry" and not a.outcome.startswith("not retried") for a in m.agent_actions)
    assert [a.step for a in m.agent_actions if a.step in ("ocr_retry", "ocr_cross_read")] == [
        "ocr_retry",
        "ocr_cross_read",
    ]
    assert len(r.report.transactions) == 3


@pytest.mark.req("REQ-11")
def test_image_balance_break_needs_review_with_partial_output():
    ocr = FakeOCR([WRONG_MD])
    svc, _, _ = service(ocr)
    r = svc.parse(req("s.png", _png()))  # image: no text layer, so only the balance chain can catch the error
    m = r.metadata
    assert m.status == "needs_review"
    assert len(r.report.transactions) == 3
    assert r.csv
    assert any(x.startswith("balance_chain: 1 break") for x in m.quality.review_reasons)


@pytest.mark.req("REQ-05")
def test_scanned_pdf_balance_break_is_reread_once_at_higher_dpi():
    ocr = FakeOCR([WRONG_MD, GOOD_MD])
    svc, _, _ = service(ocr)
    r = svc.parse(req("scan.pdf", scan_pdf()))
    assert len(ocr.calls) == 3  # read, ocr_cross_read second reading, repair
    assert ocr.calls[2][2] > ocr.calls[0][2]
    assert {c[1] for c in ocr.calls} == {"vis"}
    assert any("balance chain or date check fails" in a.reason for a in r.metadata.agent_actions)
    assert r.metadata.status == "ok"
    assert r.report.transactions[2].amount == -109


@pytest.mark.req("REQ-11")
def test_scanned_pdf_still_wrong_after_reread_needs_review():
    ocr = FakeOCR([WRONG_MD, WRONG_MD])
    svc, _, _ = service(ocr)
    r = svc.parse(req("scan.pdf", scan_pdf()))
    assert len(ocr.calls) == 3  # read, ocr_cross_read second reading, repair
    assert r.metadata.status == "needs_review"


@pytest.mark.req("REQ-13")
def test_every_page_failing_is_ocr_failed():
    ocr = FakeOCR([ModelCallFailed("bad json")])
    svc, _, _ = service(ocr)
    r = svc.parse(req("p.png", _png()))
    assert r.metadata.status == "failed"
    assert r.metadata.error_code == "ocr_failed"
    assert r.metadata.quality.failed_pages == 1


@pytest.mark.req("REQ-13")
def test_one_failed_page_gives_partial_result():
    ocr = FakeOCR([GOOD_MD, ModelCallFailed("bad json")])
    svc, _, _ = service(ocr)
    r = svc.parse(req("two.tiff", two_page_tiff()))
    assert r.metadata.status == "needs_review"
    assert r.metadata.quality.failed_pages == 1
    assert any(x.startswith("all_pages_read") for x in r.metadata.quality.review_reasons)
    assert len(r.report.transactions) == 3
    assert not r.metadata.quality.straight_through


@pytest.mark.req("REQ-13")
def test_model_unavailable_fails_cleanly():
    svc, _, events = service(FakeOCR([ModelUnavailable("model 'vis' not found")]))
    r = svc.parse(req("p.png", _png()))
    assert not r.ok
    assert r.metadata.error_code == "model_unavailable"
    assert r.report.transactions == []
    assert "job.failed" in events.names()


@pytest.mark.req("REQ-32")
def test_image_without_ocr_adapter_is_configuration_error():
    svc, _, _ = service(ocr=None)
    with pytest.raises(ConfigurationError):
        svc.parse(req("p.png", _png()))
    with pytest.raises(ConfigurationError):
        svc.parse(ParseRequest())


# ------------------------------------------------------------------ recipes: draft → run → gates → revise → save

ODD_HEADER = ["Dag", "Vad", "Kronor", "Kvar"]


def odd_csv(preamble: tuple[str, ...] = ()) -> bytes:
    rows = (
        [[line] for line in preamble]
        + [ODD_HEADER]
        + [[r["booking_date"], r["description"], sv(r["amount"]), sv(r["balance"])] for r in ROWS]
    )
    buf = io.StringIO()
    csv.writer(buf, delimiter=";").writerows(rows)
    return buf.getvalue().encode()


GOOD_RECIPE = {
    "targets": ["booking_date", "description", "amount", "balance"],
    "decimal_mark": ",",
    "sign_convention": "signed",
    "date_formats": {"booking_date": "%Y-%m-%d"},
}
SWAPPED_RECIPE = GOOD_RECIPE | {"targets": ["booking_date", "description", "balance", "amount"]}
INVALID_RECIPE = GOOD_RECIPE | {"targets": ["booking_date", "booking_date", "amount", "balance"]}


@pytest.mark.req("REQ-07")
def test_drafted_recipe_is_revised_saved_then_reused_without_the_model():
    llm = FakeLLM([INVALID_RECIPE, SWAPPED_RECIPE, GOOD_RECIPE])  # bank printed in the preamble: no bank call
    pre = ("Svenska Handelsbanken AB (publ)", "Kontoutdrag", "BIC HANDSESS")
    recipes = MemoryRecipeStore()
    svc, _, _ = service(llm=llm, recipes=recipes)
    r = svc.parse(req("odd.csv", odd_csv(preamble=pre)))
    m = r.metadata
    assert m.status == "ok"
    assert len(r.report.transactions) == len(ROWS)
    outcomes = [a.outcome.split(":")[0] for a in m.agent_actions if a.step == "recipe_draft"]
    assert outcomes == ["invalid recipe", "failed", "passed the recipe gates"]
    assert "balance_chain" in llm.calls[2]["prompt"]
    assert "Previous answer" in llm.calls[2]["prompt"]
    assert m.recipe.method == "model"
    assert m.recipe.revisions == 2
    assert m.recipe.saved
    assert m.models.calls == 3
    ((saved, sample, _),) = recipes.list()
    assert saved.origin == "model"
    assert sample is not None
    assert len(sample.expected) == min(len(ROWS), MAX_SAMPLE_ROWS)

    again = svc.parse(req("odd2.csv", odd_csv(preamble=pre)))
    assert again.metadata.recipe.method == "recipe"
    assert again.metadata.models.calls == 0
    assert len(llm.calls) == 3
    assert again.report.transactions == r.report.transactions  # identical output, no model


@pytest.mark.req("REQ-07")
def test_recipe_failing_every_revision_needs_review_with_reasons():
    llm = FakeLLM([SWAPPED_RECIPE])
    recipes = MemoryRecipeStore()
    svc, _, _ = service(llm=llm, recipes=recipes)
    r = svc.parse(req("odd.csv", odd_csv()))
    m = r.metadata
    assert len(llm.calls) == 3
    assert m.recipe.revisions == 2
    assert m.status == "needs_review"
    assert r.report.transactions
    assert not m.recipe.saved
    assert not recipes.list()
    assert any(x.startswith("balance_chain") for x in m.quality.review_reasons)


@pytest.mark.req("REQ-07")
def test_no_agents_means_unknown_header_fails():
    svc, _, _ = service(llm=FakeLLM([GOOD_RECIPE]))
    r = svc.parse(req("odd.csv", odd_csv(), use_agents=False))
    assert r.metadata.status == "failed"
    assert r.metadata.error_code == "no_table_found"


@pytest.mark.req("REQ-07")
def test_recipe_model_failure_is_reported_not_raised():
    llm = FakeLLM([ModelCallFailed("invalid JSON")])
    svc, _, _ = service(llm=llm)
    r = svc.parse(req("odd.csv", odd_csv()))
    assert r.metadata.error_code == "no_table_found"
    assert any("model call failed" in a.outcome for a in r.metadata.agent_actions)


@pytest.mark.req("REQ-07")
def test_stored_recipe_wins_over_aliases_and_learning_can_be_off():
    recipes = MemoryRecipeStore()
    svc, _, _ = service(recipes=recipes)
    first = svc.parse(req(*hb_csv(), learn_recipes=False))
    assert first.metadata.recipe.method == "alias"
    assert not first.metadata.recipe.saved
    assert not recipes.list()
    svc.parse(req(*hb_csv()))
    third = svc.parse(req(*hb_csv(), wide=True))
    assert third.metadata.recipe.method == "recipe"
    assert third.metadata.recipe.origin == "alias"


@pytest.mark.req("REQ-07")
def test_unknown_bank_recipe_is_never_learned():
    recipes = MemoryRecipeStore()
    svc, _, _ = service(llm=FakeLLM([GOOD_RECIPE]), recipes=recipes)
    r = svc.parse(req("odd.csv", odd_csv()))  # no bank printed anywhere → slug "any"
    assert r.metadata.status == "ok"
    assert r.metadata.bank.name is None
    assert not r.metadata.recipe.saved
    assert not recipes.list()


@pytest.mark.req("REQ-07")
def test_known_columns_unknown_bank_never_ask_the_model_on_later_files():
    """Rule 1: no recipe is saved for an unknown bank, so a clean alias parse must not ask the model per file."""
    bank_answer = {"bank": "Fiktivbanken", "country": "SE", "confidence": 0.7, "evidence": ["name in header"]}
    llm = FakeLLM([bank_answer])
    rows = [["Fiktivbanken AB"], ["Kontoutdrag"], ["Datum", "Text", "Belopp", "Saldo"]]
    rows += [[r["booking_date"], r["description"], sv(r["amount"]), sv(r["balance"])] for r in ROWS]
    buf = io.StringIO()
    csv.writer(buf, delimiter=";").writerows(rows)
    recipes = MemoryRecipeStore()
    svc, _, _ = service(llm=llm, recipes=recipes)
    first = svc.parse(req("a.csv", buf.getvalue().encode()))
    second = svc.parse(req("b.csv", buf.getvalue().encode()))
    for r in (first, second):
        assert r.metadata.status == "ok", r.metadata.quality.gates
        assert r.metadata.recipe.method == "alias"
        assert r.metadata.bank.name is None
        assert len(r.report.transactions) == len(ROWS)
    assert second.metadata.models.calls == 0
    assert llm.calls == []
    assert not recipes.list()


@pytest.mark.req("REQ-07")
def test_drafted_recipe_without_balance_column_is_not_learned():
    """With no balance chain nothing checks the model's mapping, so a wrong mapping would be cached."""
    llm = FakeLLM([GOOD_RECIPE | {"targets": ["booking_date", "description", "amount"]}])
    pre = ("Svenska Handelsbanken AB (publ)", "Kontoutdrag", "BIC HANDSESS")
    rows = (
        [[line] for line in pre]
        + [ODD_HEADER[:3]]
        + [[r["booking_date"], r["description"], sv(r["amount"])] for r in ROWS]
    )
    buf = io.StringIO()
    csv.writer(buf, delimiter=";").writerows(rows)
    recipes = MemoryRecipeStore()
    svc, _, _ = service(llm=llm, recipes=recipes)
    r = svc.parse(req("odd.csv", buf.getvalue().encode()))
    m = r.metadata
    assert m.recipe.method == "model"
    assert m.bank.name == "Handelsbanken"
    assert len(r.report.transactions) == len(ROWS)
    assert not m.recipe.saved
    assert not recipes.list()


@pytest.mark.req("REQ-07")
def test_recipe_from_fewer_than_three_rows_is_not_learned():
    recipes = MemoryRecipeStore()
    svc, _, _ = service(recipes=recipes)
    name, data = hb_csv()
    r = svc.parse(req(name, b"".join(data.splitlines(keepends=True)[:3])))  # header + 2 rows
    assert r.metadata.bank.name == "Handelsbanken"
    assert len(r.report.transactions) == 2
    assert not r.metadata.recipe.saved
    assert not recipes.list()


@pytest.mark.req("REQ-09")
def test_bank_detection_reads_page_one_header_only():
    # port fake (ReplayOCR) instead of patching detect_bank: a bank named only on page 2 must not be detected
    page2 = GOOD_MD.replace("# Kontoutdrag", "# Nordea Bank Abp\nKontoutdrag")
    svc, _, _ = service(ReplayOCR({1: GOOD_MD, 2: page2}))
    bank = svc.parse(req("two.tiff", two_page_tiff())).metadata.bank
    assert bank.name == "Handelsbanken"
    assert not any("Nordea" in e for e in bank.evidence)
    svc, _, _ = service(ReplayOCR({1: page2, 2: GOOD_MD}))
    bank = svc.parse(req("two.tiff", two_page_tiff())).metadata.bank
    assert any("Nordea" in e for e in bank.evidence)  # page-1 header is what detection reads


# ------------------------------------------------------------------ errors, limits, callbacks


@pytest.mark.req("REQ-13")
@pytest.mark.parametrize(
    ("name", "data", "code"),
    [
        ("e.csv", b"", "empty_file"),
        ("x.bin", b"\x01\x00\x02\x00", "unsupported_file"),
        ("n.csv", b"no;table\nhere;at all\n", "no_table_found"),
    ],
)
def test_document_errors_become_failed_results(name, data, code):
    svc, store, _ = service()
    r = svc.parse(req(name, data))
    assert r.metadata.status == "failed"
    assert r.metadata.error_code == code
    assert store.runs[-1]["error_code"] == code  # failures are recorded for the dashboard too


@pytest.mark.req("REQ-22")
def test_timeout_and_cancel():
    svc, _, _ = service(monotonic=FakeClock(step=10))
    r = svc.parse(req(*hb_csv(), timeout_s=15))
    assert r.metadata.error_code == "timeout"
    svc, _, _ = service()
    token = CancelToken()
    token.cancel()
    assert svc.parse(req(*hb_csv()), cancel=token).metadata.error_code == "cancelled"


@pytest.mark.req("REQ-22")
def test_cancel_token_is_thread_safe_event():
    import threading

    token = CancelToken()
    assert isinstance(CancelToken.cancelled, property)
    assert token.cancelled is False
    t = threading.Thread(target=token.cancel)
    t.start()
    t.join()
    assert token.cancelled is True


@pytest.mark.req("REQ-13")
def test_progress_callback_and_broken_callback():
    seen = []
    svc, _, _ = service()
    svc.parse(req(*hb_csv()), progress=lambda s, f: seen.append((s, f)))
    assert seen[-1] == ("done", 1.0)

    def boom(stage, fraction):
        raise RuntimeError("callback bug")

    assert svc.parse(req(*hb_csv()), progress=boom).ok


@pytest.mark.req("REQ-13")
def test_unexpected_exception_is_internal_error_not_crash():
    class ExplodingReader(FileReader):
        def read(self, *args, **kwargs):
            raise RuntimeError("disk on fire")

    svc, _, events = service()
    svc.reader = ExplodingReader()
    r = svc.parse(req(*hb_csv()))
    assert r.metadata.error_code == "internal"
    assert r.metadata.error is not None
    assert "disk on fire" in r.metadata.error
    assert "job.error" in events.names()


def _png(size: tuple[int, int] = (60, 40)) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", size, "white").save(buf, format="PNG")
    return buf.getvalue()


_STATEMENT_PDFS = {
    (GOOD_MD, None): "statement.pdf",
    (WRONG_MD, None): "statement_wrong.pdf",
    (GOOD_MD, ("Dag", "Dag 2", "Vad", "Kronor", "Kvar")): "statement_dag.pdf",
}


def statement_pdf(md: str = GOOD_MD, header: tuple[str, ...] | None = None) -> bytes:
    """A digital PDF laid out in real columns, holding the rows of ``md`` (text layer = ground truth).

    Loads one of the committed files in ``tests/pdf/``: the default, ``md=WRONG_MD`` and the custom-header variant.
    """
    return (Path(__file__).parent / "pdf" / _STATEMENT_PDFS[(md, header)]).read_bytes()


def scan_pdf() -> bytes:
    """An image-only PDF (no text layer): read by the model, and re-renderable at a higher DPI. Scanned at 200 dpi, so
    it is not low-resolution input (``input_quality``)."""
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (600, 800), "white").save(buf, format="PDF", resolution=200)
    return buf.getvalue()


def two_page_tiff() -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    frames = [Image.new("RGB", (60, 40), "white") for _ in range(2)]
    frames[0].save(buf, format="TIFF", save_all=True, append_images=frames[1:])
    return buf.getvalue()


# ------------------------------------------------------------------ agent answers are verified deterministically

from application.agents import DraftInput, draft_recipe  # noqa: E402
from application.bank_id import identify_bank  # noqa: E402
from domain.banks import detect_bank  # noqa: E402
from domain.mapping import ColumnMapping  # noqa: E402

RULES = TomlBankRegistry().rules()


@pytest.mark.req("REQ-09")
def test_bank_answer_must_be_named_in_text():
    text = "Handelbank Nord (fiktiv)\nKontoutdrag"
    llm = FakeLLM(
        [
            {"bank": "Handelsbanken", "country": "SE", "confidence": 0.9, "evidence": []},
            {"bank": None, "country": None, "confidence": 0, "evidence": []},
        ]
    )
    info, action = identify_bank(llm, "txt", text, detect_bank(text, [], RULES), RULES)
    assert info is None
    assert "does not appear in the text" in llm.calls[1]["prompt"]
    assert "not determinable" in action.outcome


@pytest.mark.req("REQ-09")
def test_bank_answer_maps_long_names_to_registry():
    text = "DNB Bank ASA\nKontoutskrift"
    llm = FakeLLM([{"bank": "DNB Bank ASA", "country": "NO", "confidence": 0.9, "evidence": ["header"]}])
    info, _ = identify_bank(llm, "txt", text, detect_bank(text, [], []), RULES)
    assert info is not None
    assert info.name == "DNB"
    assert info.method == "model"
    assert info.bic == "DNBANOKK"
    unknown = FakeLLM([{"bank": "Fiktivbanken", "country": "SE", "confidence": 1.0, "evidence": []}])
    info, _ = identify_bank(unknown, "txt", "Fiktivbanken AB", detect_bank("", [], []), RULES)
    assert info is not None
    assert info.name == "Fiktivbanken"
    assert info.confidence == 0.8


@pytest.mark.req("REQ-07")
def test_recipe_answer_is_validated_and_errors_are_fed_back():
    header = ["Txn Date", "Narrative", "Dr/Cr", "Value", "Ledger Balance"]
    rows = [["2026-10-01", "Card ICA", "DR", "45.00", "955.00"], ["2026-10-02", "Refund", "CR", "10.00", "965.00"]]
    wrong = {
        "targets": ["booking_date", "description", "direction", "value_date", "balance"],
        "decimal_mark": ".",
        "sign_convention": "marker",
    }
    right = wrong | {"targets": ["booking_date", "description", "direction", "amount", "balance"]}
    llm = FakeLLM([wrong, right])
    recipe, action, raw = draft_recipe(llm, "txt", DraftInput(kind="csv", header=header, rows=rows))
    assert recipe is None
    assert action.outcome.startswith("invalid recipe")
    assert raw == wrong
    recipe, action, _ = draft_recipe(
        llm, "txt", DraftInput(kind="csv", header=header, rows=rows, errors=[action.outcome], previous=raw)
    )
    assert recipe is not None
    assert recipe.sign.convention == "marker"
    assert action.reason == "revision after failed checks"
    assert "invalid recipe" in llm.calls[1]["prompt"]


@pytest.mark.req("REQ-07")
def test_direction_needs_amount_and_amount_excludes_debit_credit():
    m = ColumnMapping(
        header=["d", "t", "dc", "o", "i"], targets=["booking_date", "description", "direction", "debit", "credit"]
    )
    assert any("direction" in p for p in m.problems())
    m = ColumnMapping(header=["d", "t", "a", "o"], targets=["booking_date", "description", "amount", "debit"])
    assert any("either one amount" in p for p in m.problems())


@pytest.mark.req("REQ-13")
def test_rebuild_from_edited_markdown(tmp_path):
    from adapters.models.replay import ReplayOCR

    (tmp_path / "debug").mkdir()
    (tmp_path / "debug" / "page-001.md").write_text(GOOD_MD)
    replay = ReplayOCR.from_job(tmp_path)
    svc, _, _ = service(replay)
    r = svc.parse(req("p.png", _png(), force_ocr=True))
    assert r.ok
    assert len(r.report.transactions) == 3
    assert r.metadata.extraction[0].model == "replay"
    assert not ReplayOCR({}).pages


@pytest.mark.req("REQ-09")
@pytest.mark.parametrize(
    "answer",
    ["Fiktiv bank", "Test Bank AB", "Eurobank Test (fictional) IBAN SE00 TEST 0000 0123 4567 89 Statement period", ""],
)
def test_bank_answers_that_are_not_names_are_rejected(answer):
    text = f"{answer}\nKontoutdrag"
    llm = FakeLLM([{"bank": answer, "country": None, "confidence": 0.9, "evidence": []}])
    info, action = identify_bank(llm, "txt", text, detect_bank(text, [], []), RULES)
    assert info is None
    assert "not determinable" in action.outcome


WRONG_DATE_MD = GOOD_MD.replace("| 2026-09-29 | 2026-09-28 | TEST", "| 2026-10-29 | 2026-09-28 | TEST")


@pytest.mark.req("REQ-11")
def test_wrong_ocr_date_is_flagged_needs_review():
    ocr = FakeOCR([WRONG_DATE_MD])
    svc, _, _ = service(ocr)
    r = svc.parse(req("scan.png", _png()))
    q = r.metadata.quality
    assert r.metadata.status == "needs_review"
    assert not q.data_verified
    assert q.date_check.flagged == 1
    assert any(x.startswith("dates: 1 date(s) flagged") for x in q.review_reasons)


@pytest.mark.req("REQ-05")
def test_wrong_ocr_date_on_scanned_pdf_is_reread():
    ocr = FakeOCR([WRONG_DATE_MD, GOOD_MD])
    svc, _, _ = service(ocr)
    r = svc.parse(req("scan.pdf", scan_pdf()))
    q = r.metadata.quality
    assert len(ocr.calls) == 3  # read, ocr_cross_read second reading, repair
    assert any("date check" in a.reason for a in r.metadata.agent_actions)
    assert q.date_check.flagged == 0
    assert q.data_verified
    assert r.report.transactions[2].booking_date.day == 29


@pytest.mark.req("REQ-09")
def test_data_verified_and_bank_known_are_separate():
    svc, _, _ = service()
    name, data = corpus_file("usbank_mdy.csv")  # correct data, fictional bank
    q = svc.parse(req(name, data)).metadata.quality
    assert q.data_verified
    assert not q.bank_known
    assert not q.straight_through
    q = svc.parse(req(*hb_csv())).metadata.quality
    assert q.data_verified
    assert q.bank_known
    assert q.straight_through


@pytest.mark.req("REQ-23")
def test_untrusted_model_server_fails_the_job_with_its_own_code():
    from domain.errors import UntrustedServer

    svc, _, _ = service(FakeOCR([UntrustedServer("port 11434 is served by '/usr/bin/ssh'")]))
    r = svc.parse(req("scan.png", _png()))
    assert r.metadata.status == "failed"
    assert r.metadata.error_code == "untrusted_server"
