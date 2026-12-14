from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from adapters.telemetry.private import ContentFreeRunStore, run_recorder, traced
from adapters.telemetry.sqlite import open_read_only
from application.ports import ParseOptions, ParseRequest
from wiring import ReaderConfig, build_service

CANARY = "Canaryvagen Quillbrook"
FILE_NAME = "kontoutdrag-september.csv"


class Store:
    def emit(self, event: str, **fields: object) -> None: ...

    def record_run(self, meta: dict[str, object]) -> None: ...

    def add_run(self, meta: dict[str, object]) -> bool:
        return True


def canary_csv() -> bytes:
    balance, lines = Decimal("1000.00"), ["Reskontradatum;Transaktionsdatum;Text;Belopp;Saldo;Meddelande"]
    for i in range(6):
        amount = Decimal("-12.50") if i % 2 else Decimal("100.00")
        balance += amount
        d = date(2026, 9, 1 + i)
        lines.append(f"{d};{d};{CANARY} {i};{amount};{balance};{CANARY}".replace(".", ","))
    return (f"{CANARY} Bank AB\nKontoutdrag\n" + "\n".join(lines) + "\n").encode()


def stored_text(db: Path) -> str:
    with open_read_only(db) as c:
        runs = [r[0] for r in c.execute("SELECT metadata_json FROM runs")]
        events = [r[0] for r in c.execute("SELECT fields_json FROM events")]
    return "\n".join(runs + events)


@pytest.mark.req("REQ-24")
def test_the_switch_keeps_or_drops_content():
    store = Store()
    assert run_recorder(store, include_content=True) is store
    assert isinstance(run_recorder(store, include_content=False), ContentFreeRunStore)
    assert isinstance(traced(store, keep_file_name=True), ContentFreeRunStore)


@pytest.mark.req("REQ-24")
@pytest.mark.parametrize("content_free_log", [False, True], ids=["host", "container"])
def test_no_document_text_reaches_the_run_store(tmp_path: Path, content_free_log: bool):
    cfg = ReaderConfig(
        provider="none",
        out_dir=tmp_path / "out",
        recipes_dir=tmp_path / "recipes",
        content_free_log=content_free_log,
    )
    with build_service(cfg) as svc:
        result = svc.parse(ParseRequest(data=canary_csv(), filename=FILE_NAME, options=ParseOptions()))
    assert result.ok
    assert CANARY in result.csv
    text = stored_text(cfg.out_dir / "ocr-reader.db")
    assert '"rows"' in text
    assert CANARY not in text
    assert (FILE_NAME in text) is not content_free_log
