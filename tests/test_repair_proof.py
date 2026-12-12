"""A kept repair re-read: the text layer's numbers are overruled only where the balance chain proves the new cell."""

from __future__ import annotations

import random
from decimal import Decimal

import pytest

from application.settings import EngineSettings
from domain.chain_proof import proven_cells
from domain.document import DocPage, SourceTable
from domain.gates import band_key, vote_key
from domain.mapping import alias_mapping
from domain.recipe import apply_recipe, recipe_from_mapping
from domain.report import Transaction
from domain.table_checks import check_numbers

from .test_use_case import GOOD_MD, WRONG_MD, FakeOCR, req, scan_pdf, service, statement_pdf

HEADER = ["Datum", "Text", "Belopp", "Saldo", "Referens"]
TEXT = """Ingående saldo 1 000,00
2026-10-01 HYRA -100,00 900,00 R77
2026-10-02 KAFFE -25,00 875,00 R78
2026-10-03 BUSS -30,00 845,00 R79
Utgående saldo 845,00"""
ROWS = [
    ["", "Ingående saldo", "", "1 000,00", ""],
    ["2026-10-01", "HYRA", "-100,00", "900,00", "R77"],
    ["2026-10-02", "KAFFE", "-25,00", "875,00", "R78"],
    ["2026-10-03", "BUSS", "-30,00", "845,00", "R79"],
    ["", "Utgående saldo", "", "845,00", ""],
]
AMOUNT, BALANCE = 2, 3
MINUS = chr(0x2212)


def _rows(*edits: tuple[int, int, str]) -> list[list[str]]:
    rows = [list(r) for r in ROWS]
    for row, col, value in edits:
        rows[row][col] = value
    return rows


def _run(rows: list[list[str]], text: str, header: list[str]) -> tuple[set[tuple[int, int, int]], list[Transaction]]:
    mapping = alias_mapping(header)
    assert mapping is not None
    recipe = recipe_from_mapping(mapping, "pdf", origin="alias")
    table = SourceTable(page=1, index=1, header=header, rows=rows)
    run = apply_recipe([table], recipe)
    assert run is not None
    page = DocPage(number=1, method="ocr+text_layer", tables=[table])
    return set(proven_cells(run, recipe, [page], {1: text}, 1)), run.normalised.transactions


def _proven(rows: list[list[str]], text: str = TEXT, header: list[str] = HEADER) -> set[tuple[int, int, int]]:
    return _run(rows, text, header)[0]


# ------------------------------------------------------------------ which cells the chain proves


@pytest.mark.req("REQ-05")
def test_amount_between_two_printed_balances_is_proven():
    assert _proven(ROWS, TEXT.replace("-25,00", "-52,00")) == {(1, 2, AMOUNT)}


@pytest.mark.req("REQ-05")
def test_balance_between_two_verified_links_is_proven():
    assert _proven(ROWS, TEXT.replace("875,00", "857,00")) == {(1, 2, BALANCE)}


@pytest.mark.req("REQ-05")
def test_row_one_amount_needs_the_printed_opening_balance():
    text = TEXT.replace("-100,00", "-10,00")
    assert _proven(ROWS, text) == {(1, 1, AMOUNT)}
    assert _proven(ROWS[1:], text) == set()  # no predecessor: nothing to check row 1 against
    assert _proven(_rows((0, 3, "2 000,00")), text) == set()  # opening does not match
    misread = _rows((0, 3, "875,00"), (1, 2, "25,00"))  # opening taken from a transaction line
    assert _proven(misread) == set()


@pytest.mark.req("REQ-05")
def test_last_balance_needs_the_printed_closing_balance():
    text = TEXT.replace("BUSS -30,00 845,00", "BUSS -30,00 854,00")
    assert _proven(ROWS, text) == {(1, 3, BALANCE)}
    assert _proven(ROWS[:-1], text) == set()


@pytest.mark.req("REQ-05")
@pytest.mark.parametrize(
    ("rows", "text"),
    [
        pytest.param(ROWS, TEXT.replace("-25,00 875,00", "-52,00 857,00"), id="amount and balance of one row"),
        pytest.param(_rows((3, 2, "-40,00"), (3, 3, "835,00"))[:-1], TEXT, id="invented last amount and balance agree"),
        pytest.param(_rows((2, 2, "-26,00")), TEXT, id="link not verified"),
        pytest.param(_rows((2, 0, "2026-10-03")), TEXT.replace("-25,00", "-52,00"), id="date of another row"),
        pytest.param(_rows((2, 4, "R79")), TEXT.replace("-25,00", "-52,00"), id="reference of another row"),
        pytest.param([ROWS[0], ["2026-10-02", "KAFFE", "-125,00", "875,00", "R78"], *ROWS[3:]], TEXT, id="lost row"),
        pytest.param(
            _rows((1, 2, "-125,00"), (1, 3, "875,00"), (2, 2, "0,00")), TEXT, id="two rows merged, an empty one added"
        ),
        pytest.param(ROWS, "", id="no text layer"),
    ],
)
def test_nothing_is_proven(rows, text):
    assert _proven(rows, text) == set()


SIGNED = """Ingående saldo 275,00
2026-10-01 HYRA -50,00 225,00
2026-10-02 LÖN 25,00 250,00
Utgående saldo 250,00"""


def _read(*rows: str, opening: str = "275,00", closing: str = "250,00") -> list[list[str]]:
    """``date|text|amount|balance`` rows between the two balance lines."""
    body = [[*r.split("|"), ""] for r in rows]
    return [["", "Ingående saldo", "", opening, ""], *body, ["", "Utgående saldo", "", closing, ""]]


@pytest.mark.req("REQ-05")
def test_balance_with_a_flipped_sign_proves_nothing():
    rows = _read("2026-10-01|HYRA|-500,00|-225,00", "2026-10-02|LÖN|475,00|250,00")
    assert _proven(rows, SIGNED) == set()
    assert _proven(rows[:-2], SIGNED.replace("\n2026-10-02 LÖN 25,00 250,00", "")) == set()


@pytest.mark.req("REQ-05")
@pytest.mark.parametrize("printed", ["-50,00", "50,00-", f"{MINUS}50,00", "(50,00)", "50,00 DR"])
def test_every_printed_minus_is_read(printed):
    rows = _read("2026-10-01|HYRA|-50,00|225,00", "2026-10-02|LÖN|25,00|250,00")
    text = SIGNED.replace("-50,00", printed)
    assert _proven(rows, text.replace("225,00", "522,00")) == {(1, 1, BALANCE)}
    assert _proven(rows, text.replace(printed, "50,00").replace("225,00", "522,00")) == set()


@pytest.mark.req("REQ-05")
@pytest.mark.parametrize("printed", ["- 50,00", "50,00 -", "(50,00", "A-50,00"])
def test_a_minus_that_may_belong_elsewhere_confirms_nothing(printed):
    rows = _read("2026-10-01|HYRA|-50,00|225,00", "2026-10-02|LÖN|25,00|250,00")
    assert _proven(rows, SIGNED.replace("-50,00", printed).replace("225,00", "522,00")) == set()


@pytest.mark.req("REQ-05")
def test_a_printed_number_confirms_one_cell_in_its_own_column():
    # Amount and balance swapped, or one number read twice: the digits stand on the line, the cells do not.
    rows = _read("2026-10-01|HYRA|-50,00|225,00", "2026-10-02|LÖN|225,00|450,00", closing="450,00")
    text = SIGNED.replace("LÖN 25,00 250,00", "LÖN 450,00 225,00").replace("saldo 250,00", "saldo 450,00")
    assert _proven(rows, text) == set()
    twice = _read("2026-10-01|HYRA|225,00|225,00", "2026-10-02|LÖN|25,00|250,00", opening="0,00")
    text = SIGNED.replace("saldo 275,00", "saldo 0,00").replace("25,00 250,00", "52,00 250,00")
    assert _proven(twice, text.replace("-50,00", "225,00")) == {(1, 2, AMOUNT)}
    assert _proven(twice, text.replace("-50,00 ", "")) == set()


@pytest.mark.req("REQ-05")
def test_number_in_the_description_is_not_part_of_an_amount_or_balance():
    header = ["Datum", "Text", "Belopp", "Referens", "Saldo"]
    text = "2026-10-01 A -100,00 R1 900,00\n2026-10-02 B -10,00 77 890,00\n2026-10-03 C -20,00 R3 870,00"
    rows = [
        ["2026-10-01", "A", "-100,00", "R1", "900,00"],
        ["2026-10-02", "B", "76 990,00", "", "77 890,00"],
        ["2026-10-03", "C", "-77 020,00", "R3", "870,00"],
    ]
    assert _proven(rows, text, header) == set()


@pytest.mark.req("REQ-05")
def test_decimal_number_in_the_description_does_not_hide_the_money():
    rows = _read("2026-10-01|HYRA USD 4,50|-50,00|225,00", "2026-10-02|LÖN|25,00|250,00")
    text = SIGNED.replace("HYRA", "HYRA USD 4,50").replace("225,00", "522,00")
    assert _proven(rows, text) == {(1, 1, BALANCE)}
    assert _proven(rows, text.replace("4,50", "5,40")) == set()


@pytest.mark.req("REQ-05")
@pytest.mark.parametrize(
    "text",
    [
        pytest.param(SIGNED.replace("Ingående saldo 275,00", "Saldo 275,00"), id="no label"),
        pytest.param(SIGNED.replace("Ingående saldo 275,00", "Ingående saldo -275,00"), id="other sign"),
        pytest.param(SIGNED.replace("Ingående saldo 275,00", "Ingående saldo 0,00 Limit 275,00"), id="other number"),
    ],
)
def test_opening_balance_must_stand_behind_its_label(text):
    rows = _read("2026-10-01|HYRA|-50,00|225,00", "2026-10-02|LÖN|25,00|250,00")
    garbled = text.replace("-50,00", "-5,00")
    assert _proven(rows, SIGNED.replace("-50,00", "-5,00")) == {(1, 1, AMOUNT)}
    assert _proven(rows, garbled) == set()


@pytest.mark.req("REQ-05")
def test_chain_that_runs_backwards_in_time_proves_nothing():
    text = "2026-10-02 ICA 25,00 2 370,50 R1\n2026-10-01 LÖN 2 345,50 2 345,50 R2"
    rows = [["2026-10-02", "ICA", "25,00", "2 370,50", "R1"], ["2026-10-01", "LÖN", "25,00", "2 345,50", "R2"]]
    assert _proven(rows, text) == set()
    one_day = [["2026-10-02", *r[1:]] for r in rows]
    assert _proven(one_day, text.replace("10-01", "10-02")) == set()


_AMOUNTS = ["5,00", "25,00", "50,00", "100,00", "125,00", "250,00"]
_MINUS = ["-{}", "{}-", f"{MINUS}{{}}", "({})"]


def _sv(value: Decimal) -> str:
    return f"{value:,.2f}".replace(",", " ").replace(".", ",")


def _printed_text(rng: random.Random, opening: Decimal, rows: list[tuple[str, Decimal, Decimal]]) -> str:
    minus = rng.choice(_MINUS)

    def show(v: Decimal) -> str:
        return minus.format(_sv(-v)) if v < 0 else _sv(v)

    lines = [f"2026-10-{i + 1:02d} {d} {show(a)} {show(b)}" for i, (d, a, b) in enumerate(rows)]
    return "\n".join([f"Ingående saldo {show(opening)}", *lines, f"Utgående saldo {show(rows[-1][2])}"])


def _misread(rng: random.Random, opening: Decimal, truth: list[tuple[str, Decimal, Decimal]]) -> list[list[str]]:
    """The rows with a few wrong cells, most of them then bent until their own balance chain holds."""
    amounts, balances = [a for _, a, _ in truth], [b for _, _, b in truth]
    for _ in range(rng.randint(1, 3)):
        i, cells = rng.randrange(len(truth)), rng.choice([amounts, balances])
        other = rng.choice([*amounts, *balances, opening])
        cells[i] = rng.choice([-cells[i], cells[i] * 10, cells[i] + 1000, other, -other])
    if rng.random() < 0.9:
        for i, b in enumerate(balances):
            before = balances[i - 1] if i else opening
            if rng.random() < 0.5:
                amounts[i] = b - before
            else:
                balances[i] = before + amounts[i]
    rows = [
        [f"2026-10-{i + 1:02d}", d, _sv(a), _sv(b), ""]
        for i, ((d, _, _), a, b) in enumerate(zip(truth, amounts, balances, strict=True))
    ]
    first, last = ["", "Ingående saldo", "", _sv(opening), ""], ["", "Utgående saldo", "", _sv(balances[-1]), ""]
    return [first, *rows, last]


@pytest.mark.req("REQ-05")
def test_no_wrong_cell_is_ever_proven_against_a_true_text_layer():
    rng = random.Random(7)  # noqa: S311  seeded fuzz, not cryptography
    proven = 0
    for _ in range(1500):
        opening = Decimal(rng.choice(["0", "275", "1000", "-300"]))
        truth: list[tuple[str, Decimal, Decimal]] = []
        for _ in range(rng.randint(2, 4)):
            amount = Decimal(rng.choice(_AMOUNTS).replace(",", ".")) * rng.choice([1, -1])
            before = truth[-1][2] if truth else opening
            truth.append((rng.choice(["ICA", "BUTIK 12", "HYRA R7"]), amount, before + amount))
        rows = _misread(rng, opening, truth)
        cells, transactions = _run(rows, _printed_text(rng, opening, truth), HEADER)
        for _, row, col in cells:
            t = next(t for t in transactions if t.source_row == row + 1)
            proven += 1
            assert (t.amount if col == AMOUNT else t.balance) == truth[row - 1][col - 1], (rows, truth)
    assert proven  # readings that leave a sign to the chain


@pytest.mark.req("REQ-05")
def test_balance_between_opposite_amounts_is_not_proven():
    # Both signs flipped gives the same sum: only the balance, which the text layer contradicts, tells them apart.
    text = "2026-10-01 A -5,00 100,00 R1\n2026-10-02 B 10,00 110,00 R2\n2026-10-03 C -10,00 100,00 R3"
    rows = [
        ["2026-10-01", "A", "-5,00", "100,00", "R1"],
        ["2026-10-02", "B", "-10,00", "90,00", "R2"],
        ["2026-10-03", "C", "10,00", "100,00", "R3"],
    ]
    assert _proven(rows, text) == set()


@pytest.mark.req("REQ-05")
def test_debit_and_credit_cells_are_proven():
    header = ["Datum", "Text", "Uttag", "Insättning", "Saldo"]
    text = "2026-10-01 A 100,00 900,00\n2026-10-02 B 52,00 875,00\n2026-10-03 C 33,00 905,00"
    rows = [
        ["2026-10-01", "A", "100,00", "", "900,00"],
        ["2026-10-02", "B", "25,00", "", "875,00"],
        ["2026-10-03", "C", "", "30,00", "905,00"],
    ]
    assert _proven(rows, text, header) == {(1, 1, 2), (1, 2, 3)}


@pytest.mark.req("REQ-05")
def test_neighbour_read_from_an_image_alone_proves_nothing():
    mapping = alias_mapping(HEADER)
    assert mapping is not None
    recipe = recipe_from_mapping(mapping, "pdf", origin="alias")
    first = SourceTable(page=1, index=1, header=HEADER, rows=ROWS[:2])
    second = SourceTable(page=2, index=1, header=HEADER, rows=ROWS[2:])
    run = apply_recipe([first, second], recipe)
    assert run is not None
    assert run.normalised.transactions[1].balance_verified
    text = "\n".join(TEXT.replace("-25,00", "-52,00").splitlines()[2:])

    def proven(method):
        pages = [
            DocPage(number=1, method=method, tables=[first]),
            DocPage(number=2, method="ocr+text_layer", tables=[second]),
        ]
        return set(proven_cells(run, recipe, pages, {2: text}, 2))

    assert proven("text") == {(1, 0, AMOUNT)}
    assert proven("ocr") == set()


@pytest.mark.req("REQ-05")
def test_check_numbers_skips_only_the_exempt_cell():
    table = SourceTable(page=1, index=1, header=HEADER, rows=[["2026-10-01", "A", "-1,00", "9,00", "R5"]])
    both = check_numbers([table], "2026-10-01")
    assert "3 cell(s)" in both[0]
    assert "2 cell(s)" in check_numbers([table], "2026-10-01", {(1, 0, AMOUNT)})[0]


# ------------------------------------------------------------------ whole parse


def _gate(result) -> bool:
    return next(g.passed for g in result.metadata.quality.gates if g.name == "page_checks")


def _repaired(md: str):
    ocr = FakeOCR([md])
    result = service(ocr)[0].parse(req("s.pdf", statement_pdf(md=WRONG_MD)))
    assert len(ocr.calls) == 1  # no extra model call
    assert result.metadata.extraction[0].method == "ocr+text_layer"
    return result


@pytest.mark.req("REQ-05")
def test_money_fixed_and_chain_verified_passes_page_checks():
    r = _repaired(GOOD_MD)
    m = r.metadata
    assert _gate(r)
    assert m.status == "ok"
    assert m.quality.review_reasons == []
    assert m.extraction[0].warnings == []
    assert r.report.transactions[2].amount == Decimal("-109.00")
    assert len(m.agent_actions) == 1
    assert "1 cell(s) not in the PDF text layer proven by the balance chain" in m.agent_actions[0].outcome


@pytest.mark.req("REQ-05")
@pytest.mark.parametrize(
    "md",
    [
        pytest.param(
            GOOD_MD.replace("| 2026-09-29 | 2026-09-28 | TEST", "| 2026-09-30 | 2026-09-28 | TEST"), id="date"
        ),
        pytest.param(GOOD_MD.replace("2026-09-29", "2026-09-28"), id="date printed on another row"),
        pytest.param(
            GOOD_MD.replace("2026-09-29 | 2026-09-28", "2026-09-28 | 2026-09-29"), id="booking and value date swapped"
        ),
        pytest.param(GOOD_MD.replace("TEST & GRILL DEMO", "TEST & GRILL 4711"), id="number in the description"),
        pytest.param(GOOD_MD.replace("-21 304,16", "-21 340,16"), id="row 1 amount without an opening balance"),
    ],
)
def test_unproven_number_still_needs_review(md):
    r = _repaired(md)
    assert not _gate(r)
    assert r.metadata.status == "needs_review"
    assert r.metadata.extraction[0].warnings


@pytest.mark.req("REQ-05")
def test_chain_not_verified_still_needs_review():
    md = GOOD_MD.replace("-9 000,00", "-9 100,00")
    ocr = FakeOCR([md])
    r = service(ocr)[0].parse(req("s.pdf", statement_pdf(md=WRONG_MD)))
    assert r.metadata.status == "needs_review"
    assert not any(g.passed for g in r.metadata.quality.gates if g.name == "balance_chain")


@pytest.mark.req("REQ-05")
def test_scanned_page_vote_records_are_unchanged():
    svc, store, _ = service(FakeOCR([WRONG_MD, GOOD_MD]), settings=EngineSettings(model="vis", keep_files="always"))
    r = svc.parse(req("scan.pdf", scan_pdf()))
    assert r.metadata.status == "ok"
    assert r.metadata.extraction[0].method == "ocr"
    assert "proven by" not in "".join(a.outcome for a in r.metadata.agent_actions)
    assert f"{r.job_id}/{band_key(1, 0)}" in store.files
    assert f"{r.job_id}/{vote_key(1)}" not in store.files
