"""Schema 3.0: a bank file with several accounts gives one result per account, only when every page names its own."""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Sequence
from decimal import Decimal

import pytest

from adapters.readers import FileReader
from adapters.telemetry.private import without_content
from domain.account_split import MAX_ACCOUNTS, account_groups, repeated_accounts
from domain.document import DocPage, SourceTable
from domain.mapping import RawRow
from domain.report import SCHEMA_VERSION, AccountInfo

from .test_bank_file_report import ForbiddenModel, _parse
from .test_bank_file_statements import IBAN_A, IBAN_B, MT_ONE, MT_TWO, ONE, TWO, _camt, _gate, _mt, _ofx
from .test_camt053 import _doc as camt_doc
from .test_use_case import req, service

B_ONE = ONE.replace(IBAN_A, IBAN_B)
B_BROKEN = B_ONE.replace("130.00", "999.00")
THREE = _camt("105.00", [("5.00", "DBIT", "2024-03-06")], "100.00")


def _sek(text: str, account: str) -> str:
    return text.replace("EUR", "SEK").replace("ACC", account)


def _failed(gates: Sequence) -> list[str]:
    return [g.name for g in gates if not g.passed]


def _is_merged(result) -> bool:
    gate = _gate(result)
    return (
        gate is not None
        and not gate.passed
        and len(result.report.accounts) == 1
        and not result.metadata.quality.accounts
    )


@pytest.mark.req("REQ-12")
def test_schema_version_is_three() -> None:
    assert SCHEMA_VERSION == "3.0"


# ------------------------------------------------------------------ the report


@pytest.mark.req("REQ-10")
def test_the_report_holds_one_entry_per_account_in_file_order() -> None:
    report = _parse("two.xml", camt_doc(B_ONE, TWO)).report

    assert [a.account.iban for a in report.accounts] == [IBAN_B, IBAN_A]
    assert [(a.opening_balance, a.closing_balance, a.rows) for a in report.accounts] == [
        (Decimal(100), Decimal(130), 2), (Decimal(130), Decimal(105), 2)
    ]  # fmt: skip
    assert [a.period_start.isoformat() for a in report.accounts if a.period_start] == ["2024-03-01", "2024-03-03"]
    assert [t.account_index for t in report.transactions] == [0, 0, 1, 1]
    assert report.account == AccountInfo()
    assert (report.opening_balance, report.closing_balance, report.currency) == (None, None, "SEK")
    assert [str(report.period_start), str(report.period_end)] == ["2024-03-01", "2024-03-04"]


@pytest.mark.req("REQ-10")
@pytest.mark.parametrize(
    ("name", "data"), [("a.xml", camt_doc(ONE)), ("a.sta", MT_ONE.encode()), ("j.xml", camt_doc(ONE, TWO))]
)
def test_an_ordinary_file_has_one_entry_equal_to_the_report(name: str, data: bytes) -> None:
    result = _parse(name, data)
    [entry] = result.report.accounts
    own = entry.model_dump(exclude={"rows"})
    assert {k: getattr(result.report, k) for k in own} | {"account": own["account"]} == own
    assert result.report.account.model_dump() == own["account"]
    assert entry.rows == len(result.report.transactions)
    assert result.metadata.quality.accounts == []
    assert {t.account_index for t in result.report.transactions} == {0}


@pytest.mark.req("REQ-13")
def test_a_failed_file_has_no_account() -> None:
    assert _parse("x.sta", b":20:A\n:25:ACC\n").report.accounts == []


@pytest.mark.req("REQ-10")
def test_an_iban_and_a_number_go_to_their_own_fields() -> None:
    report = _parse("two.sta", (_sek(MT_ONE, IBAN_A) + _sek(MT_TWO, "3333444")).encode()).report
    assert [(a.account.iban, a.account.number) for a in report.accounts] == [(IBAN_A, None), (None, "3333444")]


@pytest.mark.req("REQ-10")
def test_an_ofx_number_is_the_account_id_alone() -> None:
    data = _ofx(("STMTRS", "1111222", "SEK", "-1.00"), ("STMTRS", "3333444", "SEK", "2.00"))
    assert [a.account.number for a in _parse("a.ofx", data).report.accounts] == ["1111222", "3333444"]


@pytest.mark.req("REQ-10")
def test_accounts_that_share_a_number_keep_their_whole_id() -> None:
    pages = [_page(n, f"1/7777777/{kind}", "SEK", own="7777777") for n, kind in ((1, "CHECKING"), (2, "SAVINGS"))]
    assert [g.account.number for g in account_groups(pages)] == ["1/7777777/CHECKING", "1/7777777/SAVINGS"]


@pytest.mark.req("REQ-10")
def test_interleaved_statements_of_one_account_join() -> None:
    result = _parse("aba.xml", camt_doc(ONE, B_ONE, TWO, THREE))
    assert result.metadata.status == "ok", result.metadata.quality.gates
    assert [(a.opening_balance, a.closing_balance, a.rows) for a in result.report.accounts] == [
        (100, 100, 5),
        (100, 130, 2),
    ]
    assert [t.booking_date.day for t in result.report.transactions] == [1, 2, 3, 4, 6, 1, 2]


@pytest.mark.req("REQ-10")
def test_interleaved_statements_newest_first_join() -> None:
    result = _parse("aba.xml", camt_doc(TWO, B_ONE, ONE))
    assert result.metadata.status == "ok", result.metadata.quality.gates
    assert [t.booking_date.day for t in result.report.transactions] == [1, 2, 3, 4, 1, 2]


# ------------------------------------------------------------------ gates per account


@pytest.mark.req("REQ-11")
def test_gates_are_judged_per_account() -> None:
    result = _parse("two.xml", camt_doc(TWO, B_BROKEN))
    quality = result.metadata.quality

    assert result.metadata.status == "needs_review"
    assert [(a.index, a.status, a.data_verified, a.rows) for a in quality.accounts] == [
        (0, "ok", True, 2), (1, "needs_review", False, 2)
    ]  # fmt: skip
    assert _failed(quality.accounts[0].gates) == []
    assert _failed(quality.accounts[1].gates) == ["opening_plus_sum_is_closing"]
    assert _failed(quality.gates) == ["opening_plus_sum_is_closing"]
    [gate] = [g for g in quality.gates if not g.passed]
    assert gate.detail.startswith("account 2: opening 100")
    assert quality.review_reasons == [f"opening_plus_sum_is_closing: {gate.detail}"]
    assert (quality.data_verified, quality.straight_through) == (False, False)


@pytest.mark.req("REQ-10")
def test_file_counts_are_sums_and_no_pass_rate_is_claimed() -> None:
    quality = _parse("two.xml", camt_doc(ONE, B_ONE)).metadata.quality
    assert (quality.rows, quality.skipped_lines, quality.date_check.checked) == (4, 4, 4)
    assert (quality.balance_check.pass_rate, quality.balance_check.links) == (None, 0)
    assert quality.estimated_quality == 0.9
    assert {g.name: g.detail for g in quality.gates}["rows_found"] == "2 transaction(s)"


@pytest.mark.req("REQ-10")
def test_a_parse_error_of_one_account_leaves_the_other_verified() -> None:
    bad = B_ONE.replace(">50.00<", ">5x0.00<")
    quality = _parse("two.xml", camt_doc(ONE, bad)).metadata.quality
    assert [a.status for a in quality.accounts] == ["ok", "needs_review"]
    assert (quality.parse_errors, quality.error_rate) == (1, 0.25)


@pytest.mark.req("REQ-10")
def test_a_statement_twice_in_one_account_still_fails() -> None:
    result = _parse("aab.xml", camt_doc(ONE, B_ONE, ONE))
    quality = result.metadata.quality
    assert [a.status for a in quality.accounts] == ["needs_review", "ok"]
    assert "statements_distinct" in _failed(quality.accounts[0].gates)


@pytest.mark.req("REQ-10")
def test_a_gap_between_statements_of_one_account_still_fails() -> None:
    gap = TWO.replace("130.00", "131.00").replace("105.00", "106.00")
    quality = _parse("gap.xml", camt_doc(ONE, B_ONE, gap)).metadata.quality
    assert [a.status for a in quality.accounts] == ["needs_review", "ok"]


@pytest.mark.req("REQ-10")
def test_one_statement_under_two_account_ids_fails() -> None:
    result = _parse("same.xml", camt_doc(ONE, B_ONE.replace("<IBAN>", "<IBAN> ")))
    assert [a.status for a in result.metadata.quality.accounts] == ["ok", "needs_review"]
    assert _failed(result.metadata.quality.gates) == ["statements_distinct"]


@pytest.mark.req("REQ-10")
def test_one_fee_that_two_accounts_pay_is_no_repeat() -> None:
    fee = RawRow({"booking_date": "2024-03-01"}, {}, text="2024-03-01 | Fee | -5.00", page=1, row=2)
    named = RawRow({"booking_date": "2024-03-01", "reference": "R1"}, {}, text="R1", page=1, row=2)
    assert repeated_accounts([[fee], [fee]]) == {}
    assert list(repeated_accounts([[named], [named]])) == [1]


# ------------------------------------------------------------------ ids


@pytest.mark.req("REQ-10")
@pytest.mark.parametrize(
    ("name", "parts", "joined"),
    [
        ("i.sta", [_sek(MT_ONE, IBAN_A), _sek(MT_TWO, IBAN_B)], "".join),
        ("c.sta", [MT_ONE, MT_ONE.replace("EUR", "USD")], "".join),
        ("c.xml", [ONE, ONE.replace("SEK", "EUR")], None),
        ("n.xml", [THREE.replace("SEK", "EUR"), THREE, B_ONE], None),
    ],
    ids=["two-ibans", "mt940-currencies", "camt-currencies", "three-groups"],
)
def test_ids_are_unique_and_those_of_the_statement_in_its_own_file(name: str, parts: list[str], joined) -> None:
    def data(some: list[str]) -> bytes:
        return joined(some).encode() if joined else camt_doc(*some)

    both = [t.transaction_id for t in _parse(name, data(parts)).report.transactions]
    alone = [t.transaction_id for p in parts for t in _parse(name, data([p])).report.transactions]
    assert both == alone
    assert len(set(both)) == len(both)


@pytest.mark.req("REQ-10")
def test_ofx_accounts_that_share_a_number_keep_their_own_ids() -> None:
    one = _ofx(("STMTRS", "7777777", "SEK", "-1.00")).decode()
    head, body = one.split("<STMTRS>")[0], "<STMTRS>" + one.split("<STMTRS>")[1].replace("</OFX>", "")
    parts = [body.replace("7777777", f"7777777\n<ACCTTYPE>{kind}") for kind in ("SAVINGS", "CHECKING")]

    def ids(text: str) -> list[str]:
        return [t.transaction_id for t in _parse("a.ofx", (head + text + "</OFX>").encode()).report.transactions]

    both = ids("".join(parts))
    assert both == ids(parts[0]) + ids(parts[1])
    assert len(set(both)) == 2


@pytest.mark.req("REQ-10")
def test_a_statement_without_a_currency_keeps_its_id_when_it_joins_an_account() -> None:
    rows = [("STMTRS", "1111111", "SEK", "-1.00"), ("STMTRS", "2222222", "EUR", "2.00"), ("STMTRS", "1111111", "", "3")]
    one = _ofx(*rows).decode()
    head, *blocks = one.replace("</OFX>", "").split("<STMTRS>")

    def ids(some: list[str]) -> set[str]:
        text = head + "".join(f"<STMTRS>{b}" for b in some) + "</OFX>"
        return {t.transaction_id for t in _parse("a.ofx", text.encode()).report.transactions}

    assert ids(blocks) == ids(blocks[:1]) | ids(blocks[1:2]) | ids(blocks[2:])
    assert len(ids(blocks)) == 3


@pytest.mark.req("REQ-24")
def test_the_quality_of_an_account_quotes_no_document_text() -> None:
    bad = MT_TWO.replace("ACC", "OTHER").replace(":61:240103", f":61:{IBAN_B}").replace(":86:B", f":86:B\n:61{IBAN_B}")
    quality = _parse("a.sta", (MT_ONE + bad).encode()).metadata.quality
    broken = quality.accounts[1]
    assert broken.status == "needs_review"
    assert broken.review_reasons == _failed(broken.gates)
    assert {g.detail for a in quality.accounts for g in a.gates} == {""}
    assert [a.balance_check.details + a.date_check.details for a in quality.accounts] == [[], []]


# ------------------------------------------------------------------ what stays one report


MIXED_MT = _mt("B", "OTHER", "C2401021,00", "240103C1,00", "C2401032,00").replace("62F:C240103EUR", "62F:C240103USD")
CURSYM = b"<CURRENCY><CURSYM>EUR</CURRENCY><NAME>N2"
PENDING_ONLY = _camt("1.00", [("9.00", "DBIT", "2024-03-03")], "1.00", iban="SE0000").replace("BOOK", "PDNG")
A_SEK, A_EUR, A_NONE = ("STMTRS", "1", "SEK", "-1.00"), ("STMTRS", "1", "EUR", "2.00"), ("STMTRS", "1", "", "3.00")
B_SEK = ("STMTRS", "2", "SEK", "2.00")


@pytest.mark.req("REQ-10")
@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("unknown.xml", camt_doc(ONE, TWO.replace(IBAN_A, ""), B_ONE)),
        ("mixed-rows.xml", camt_doc(ONE, B_ONE.replace('Ccy="SEK">20.00', 'Ccy="EUR">20.00'))),
        ("mixed.sta", (MT_ONE + MIXED_MT).encode()),
        ("same-account.sta", (MT_ONE.replace("ACC", IBAN_A) + MT_TWO.replace("ACC", "58398257466")).encode()),
        ("cursym.ofx", _ofx(A_SEK, B_SEK).replace(b"<NAME>N2", CURSYM)),
        ("no-currency.ofx", _ofx(A_SEK, A_EUR, A_NONE)),
        ("pending-only.xml", camt_doc(ONE, B_ONE, PENDING_ONLY)),
    ],
)
def test_a_doubtful_file_stays_one_report_that_needs_review(name: str, data: bytes) -> None:
    result = _parse(name, data)
    assert _is_merged(result), (result.metadata.quality.gates, result.report.accounts)
    assert result.metadata.status == "needs_review"


@pytest.mark.req("REQ-10")
def test_a_page_without_a_currency_joins_its_accounts_only_one() -> None:
    data = _ofx(("STMTRS", "1", "SEK", "-1.00"), ("STMTRS", "2", "EUR", "2.00"), ("STMTRS", "1", "", "3.00"))
    report = _parse("a.ofx", data).report
    assert [(a.account.number, a.currency, a.rows) for a in report.accounts] == [("1", "SEK", 2), ("2", "EUR", 1)]


@pytest.mark.req("REQ-10")
def test_an_empty_statement_makes_no_account() -> None:
    empty = ":20:E\n:25:EMPTY\n:60F:C240101EUR1,00\n:62F:C240102EUR1,00\n"
    result = _parse("e.sta", (MT_ONE + empty + MT_TWO.replace("ACC", "OTHER")).encode())
    assert result.metadata.status == "ok", result.metadata.quality.gates
    assert [a.account.number for a in result.report.accounts] == ["ACC", "OTHER"]


@pytest.mark.req("REQ-10")
def test_an_empty_statement_whose_balance_moved_is_never_dropped() -> None:
    moved = ":20:E\n:25:EMPTY\n:60F:C240101EUR1,00\n:62F:C240102EUR2,00\n"
    result = _parse("e.sta", (MT_ONE + moved + MT_TWO.replace("ACC", "OTHER")).encode())
    assert result.metadata.status == "needs_review"
    assert _is_merged(result)


@pytest.mark.req("REQ-10")
def test_pending_entries_are_counted_for_their_account() -> None:
    pending = B_ONE.replace("<Sts>BOOK", "<Sts>PDNG", 1).replace("130.00", "80.00")
    report = _parse("p.xml", camt_doc(ONE, pending)).report
    assert [a.pending_rows for a in report.accounts] == [0, 1]
    assert report.pending_rows == 1


@pytest.mark.req("REQ-10")
def test_a_bic_before_the_slash_is_no_part_of_the_account() -> None:
    text = MT_ONE.replace("ACC", "DEUTDEFF/1111222") + MT_TWO.replace("ACC", "1111222")
    result = _parse("a.sta", text.encode())
    assert result.metadata.status == "ok", result.metadata.quality.gates
    assert [(a.account.number, a.rows) for a in result.report.accounts] == [("1111222", 2)]


@pytest.mark.req("REQ-10")
def test_a_prefix_that_is_no_bic_stays_part_of_the_account() -> None:
    page = FileReader().read(MT_ONE.replace("ACC", "50070010/1111222").encode(), "a.sta").document.pages[0]
    assert (page.account, page.bic) == ("50070010/1111222", None)


@pytest.mark.req("REQ-10")
def test_one_number_at_two_banks_is_a_doubt() -> None:
    text = MT_ONE.replace("ACC", "DEUTDEFF/1111222") + MT_TWO.replace("ACC", "SWEDSESS/1111222")
    result = _parse("a.sta", text.encode())
    assert _is_merged(result)
    assert result.metadata.status == "needs_review"


@pytest.mark.req("REQ-10")
@pytest.mark.parametrize(
    ("a", "b", "is_doubt"),
    [
        ("50070010/1111222", "1111222", True),
        ("0001111222", "1111222", True),
        ("11-11-222", "1111222", True),
        ("51111", "1111", False),
        ("1111222SEK", "1111222", True),
        ("1/1111222/CHECKING", "1/1111222/SAVINGS", False),
        ("1111222", "1111223", False),
    ],
)
def test_two_numbers_of_which_one_ends_the_other_may_be_one_account(a: str, b: str, is_doubt: bool) -> None:
    assert (account_groups([_page(1, a, "SEK"), _page(2, b, "SEK")]) == []) is is_doubt


@pytest.mark.req("REQ-10")
@pytest.mark.parametrize("written", ["/", "BANKBIC/", "SWEDSESS/", "SWEDSESS/ -", "---", ""])
def test_an_account_without_a_letter_or_digit_is_unknown(written: str) -> None:
    text = MT_ONE.replace("ACC", written)
    assert FileReader().read(text.encode(), "a.sta").document.pages[0].account is None
    assert _is_merged(_parse("a.sta", (text + MT_TWO.replace("ACC", "1111222")).encode()))


@pytest.mark.req("REQ-10")
def test_an_empty_account_of_another_format_is_unknown() -> None:
    camt = camt_doc(ONE.replace(f"<IBAN>{IBAN_A}</IBAN>", "<Othr><Id>--</Id></Othr>"))
    data = _ofx(("STMTRS", "-", "SEK", "-1.00"))  # it has a BANKID
    for name, content in (("a.xml", camt), ("a.ofx", data)):
        assert FileReader().read(content, name).document.pages[0].account is None


def _page(number: int, account: str | None, currency: str | None, own: str | None = None) -> DocPage:
    table = SourceTable(number, 1, ["Date"], [["x"]])
    return DocPage(number, "sheet", tables=[table], account=account, currency=currency, account_number=own)


@pytest.mark.req("REQ-10")
def test_a_file_with_more_accounts_than_the_limit_is_not_split() -> None:
    pages = [_page(n, f"ACCOUNT{n:05d}", "SEK") for n in range(MAX_ACCOUNTS + 1)]
    assert len(account_groups(pages[:-1])) == MAX_ACCOUNTS
    assert account_groups(pages) == []


@pytest.mark.req("REQ-10")
def test_pages_that_name_nothing_are_never_split() -> None:
    assert account_groups([_page(1, None, None), _page(2, None, None)]) == []
    assert account_groups([_page(1, None, "SEK"), _page(2, None, "EUR")]) == []


# ------------------------------------------------------------------ outputs


TWO_IBANS = camt_doc(ONE, TWO.replace(IBAN_A, IBAN_B))


def _stored(**options):
    svc, store, events = service(ForbiddenModel(), ForbiddenModel())
    return svc, store, events, svc.parse(req("two.xml", TWO_IBANS, **options))


@pytest.mark.req("REQ-10")
def test_every_csv_names_the_rows_own_account() -> None:
    _, store, _, result = _stored(wide=True)
    for text in (result.csv, store.files[f"{result.job_id}/parsed_wide.csv"].decode()):
        rows = list(csv.DictReader(io.StringIO(text)))
        assert [r["account"] for r in rows] == [IBAN_A, IBAN_A, IBAN_B, IBAN_B]


@pytest.mark.req("REQ-10")
def test_a_dialect_without_an_account_column_gets_one_file_per_account() -> None:
    options = {"dialects": ["handelsbanken"]}
    svc, store, events, result = _stored(**options)
    files = [store.files[f"{result.job_id}/handelsbanken-{i}.csv"].decode() for i in (1, 2)]
    assert [len(f.splitlines()) for f in files] == [3, 3]
    assert "handelsbanken_csv" not in result.artifacts
    hit = svc.parse(req("two.xml", TWO_IBANS, use_cache=True, **options))
    assert "job.cached" in events.names()
    assert hit.artifacts == result.artifacts
    assert hit.report == result.report


@pytest.mark.req("REQ-10")
def test_stored_rows_keep_their_account_index() -> None:
    svc, _, _, result = _stored()
    page = svc.get_job_rows(result.job_id)
    assert page is not None
    assert [t.account_index for t in page.items] == [0, 0, 1, 1]


@pytest.mark.req("REQ-24")
@pytest.mark.parametrize("second", [TWO.replace(IBAN_A, IBAN_B), B_BROKEN])
def test_no_account_number_is_in_a_run_record(second: str) -> None:
    meta = _parse("two.xml", camt_doc(ONE, second)).metadata
    kept = without_content(json.loads(meta.model_dump_json()))
    assert "accounts" not in kept["quality"]
    for text in (meta.model_dump_json(), json.dumps(kept)):
        assert IBAN_A[4:] not in text
        assert IBAN_B[4:] not in text


@pytest.mark.req("REQ-10")
@pytest.mark.parametrize("as_rows", [False, True])
def test_the_rows_of_a_split_file_validate_per_account(as_rows: bool) -> None:
    from application.validate_accounts import transactions_csv

    svc, _, _, result = _stored()
    quality = svc.validate_csv(transactions_csv(result.report.transactions) if as_rows else result.csv)
    assert [(a.index, a.rows, a.status) for a in quality.accounts] == [(0, 2, "ok"), (1, 2, "ok")]
    assert (quality.rows, quality.data_verified) == (4, True)


@pytest.mark.req("REQ-10")
def test_rows_with_one_account_validate_as_before() -> None:
    from application.validate_accounts import transactions_csv
    from domain.export import standard_csv
    from domain.report import StatementReport

    rows = _parse("a.xml", camt_doc(ONE)).report.transactions
    assert transactions_csv(rows) == standard_csv(StatementReport(transactions=rows))
