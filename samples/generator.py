# pii-scan: synthetic
"""The one source of every transaction in ``samples/``: invented words and a fixed seed, nothing read from anywhere.

    uv run python samples/generator.py          # write the text samples again
    uv run python samples/generator.py --check  # exit 1 when a committed one differs

Standard library only. Each number comes from ``Random(SEED).random()``, which Python keeps stable between versions.
"""

from __future__ import annotations

import csv
import io
import random
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

SEED = 20261201
ROWS, BENCH_ROWS, PHOTO_ROWS = 465, 45, 20
START, DAYS = date(2026, 9, 28), 60
OPENING = Decimal("80000.00")
HERE = Path(__file__).resolve().parent
STANDARD = ("booking_date", "value_date", "description", "amount", "currency", "balance", "reference")
PLAIN = ("booking_date", "description", "amount", "balance")

# Invented names. None is a shop, an employer, a person or a place.
SHOPS = (
    "PROVMATEN", "TESTLIVS", "EXEMPELBOKHANDELN", "PÅHITTADE KAFÉT", "FIKTIVA APOTEKET", "ATTRAPPGRILLEN",
    "DEMOBENSIN", "LÅTSASBION", "MALLBUTIKEN", "PROVBAGERIET", "TEST & SÖNER", "EXEMPELSPORT",
)  # fmt: skip
PLACES = ("TESTSTAD", "PROVBY", "EXEMPELVIK", "ÖVRE FIKTIVA", "MALLHAMN")
PEOPLE = ("Test A", "Prov B", "Exempel C", "Fiktiv D")
BILLS = (
    "AUTOGIRO PROVFÖRSÄKRING",
    "AUTOGIRO TESTEL",
    "HYRA PROVGATAN 1",
    "AVGIFT TESTGYM",
    "RÄNTA PROVLÅN 0000 000 000",
)
INCOME = ("LÖN TESTBOLAGET AB", "ÅTERBÄRING EXEMPELKASSAN")


@dataclass(frozen=True)
class Txn:
    booking: date
    value: date
    text: str
    amount: Decimal
    balance: Decimal


def rows() -> list[Txn]:
    """All transactions, oldest first; every balance follows from the one before."""
    rng = random.Random(SEED)  # noqa: S311  # test data, not security

    def number(low: int, high: int) -> int:
        return low + int(rng.random() * (high - low + 1))

    def pick(words: Sequence[str]) -> str:
        return words[number(0, len(words) - 1)]

    def one() -> tuple[str, int]:
        kind = number(1, 100)
        if kind <= 6:
            return pick(INCOME), number(900_000, 2_600_000)
        if kind <= 13:
            return pick(BILLS), -number(9_900, 420_000)
        if kind <= 19:
            return f"SWISH BETALNING {pick(PEOPLE)}", -number(5, 90) * 1000
        return f"{pick(SHOPS)} {pick(PLACES)}", -number(1_900, 99_900)

    out, balance = [], OPENING
    for i in range(ROWS):
        value = START + timedelta(days=i * DAYS // ROWS)
        booking = value + timedelta(days=number(0, 1) if i else 0)
        text, ore = one()
        amount = Decimal(ore).scaleb(-2)
        balance += amount
        out.append(Txn(max(booking, out[-1].booking) if out else booking, value, text, amount, balance))
    return out


def sv(amount: Decimal, thousands: str = "") -> str:
    return f"{amount:,.2f}".replace(",", "\0").replace(".", ",").replace("\0", thousands)


def table(lines: list[list[str]], delimiter: str = ",") -> str:
    buf = io.StringIO()
    csv.writer(buf, delimiter=delimiter, lineterminator="\n").writerows(lines)
    return buf.getvalue()


def truth(txns: list[Txn], columns: Sequence[str] = STANDARD) -> bytes:
    def line(t: Txn) -> list[str]:
        full = {
            "booking_date": t.booking.isoformat(), "value_date": t.value.isoformat(), "description": t.text,
            "amount": f"{t.amount:.2f}", "currency": "SEK", "balance": f"{t.balance:.2f}", "reference": "",
        }  # fmt: skip
        return [full[c] for c in columns]

    return table([list(columns), *(line(t) for t in txns)]).encode()


def handelsbanken(txns: list[Txn]) -> bytes:
    head = ["Reskontradatum", "Transaktionsdatum", "Text", "Belopp", "Saldo", "Meddelande"]
    body = [[t.booking.isoformat(), t.value.isoformat(), t.text, sv(t.amount), sv(t.balance), ""] for t in txns]
    return table([head, *body], ";").encode()


def nordbank(txns: list[Txn]) -> bytes:
    pre = [["Nordbank Test AB (fiktiv)"], ["Kontoutdrag"], ["Clearingnummer: 9999", "Konto: 1234 56 78901"], []]
    head = ["Bokföringsdag", "Valutadag", "Beskrivning", "Belopp", "Saldo"]
    body = [
        [f"{t.booking:%y-%m-%d}", f"{t.value:%y-%m-%d}", t.text, sv(t.amount, " "), sv(t.balance, " ")]
        for t in reversed(txns)
    ]
    return table([*pre, head, *body], ";").encode("cp1252")


def eurobank(txns: list[Txn]) -> bytes:
    pre = [["Eurobank Test (fictional)"], ["IBAN", "SE00 TEST 0000 0123 4567 89"], ["Statement period", "", ""], []]
    body = [["Date", "Description", "Money out", "Money in", "Balance", "Currency"]]
    for t in txns:
        sides = [f"{-t.amount:,.2f}", ""] if t.amount < 0 else ["", f"{t.amount:,.2f}"]
        body.append([f"{t.booking:%d/%m/%Y}", t.text, *sides, f"{t.balance:,.2f}", "SEK"])
    return table([*pre, *body]).encode()


def usbank(txns: list[Txn]) -> bytes:
    def money(amount: Decimal) -> str:
        return f"(${-amount:,.2f})" if amount < 0 else f"${amount:,.2f}"

    head = ["Posting Date", "Description", "Amount", "Running Balance"]
    return table([head, *([f"{t.booking:%m/%d/%Y}", t.text, money(t.amount), money(t.balance)] for t in txns)]).encode()


def direction(txns: list[Txn]) -> bytes:
    body = [
        [t.booking.isoformat(), t.text, sv(abs(t.amount)), "D" if t.amount < 0 else "K", sv(t.balance)] for t in txns
    ]
    return table([["Datum", "Text", "Belopp", "D/K", "Saldo"], *body], "\t").encode("utf-8-sig")


def fixed_width(txns: list[Txn]) -> bytes:
    fmt = "{:<12}{:<36}{:>14}{:>14}"
    lines = ["KONTOUTDRAG  Fixbank Test (fiktiv)", "Konto 6000 123 456 789", ""]
    lines.append(fmt.format("Datum", "Text", "Belopp", "Saldo"))
    lines += [fmt.format(t.booking.isoformat(), t.text[:34], sv(t.amount), sv(t.balance)) for t in txns]
    return "\n".join(lines).encode()


def html(txns: list[Txn]) -> bytes:
    head = "".join(f"<th>{h}</th>" for h in ("Bokföringsdatum", "Text", "Belopp", "Saldo"))
    body = "".join(
        f"<tr><td>{t.booking.isoformat()}</td><td>{t.text.replace('&', '&amp;')}</td>"
        f"<td>{sv(t.amount)}</td><td>{sv(t.balance)}</td></tr>"
        for t in txns
    )
    return f"<html><body><table><tr>{head}</tr>{body}</table></body></html>".encode()


TEXT_FORMATS: dict[str, tuple[Callable[[list[Txn]], bytes], tuple[str, ...]]] = {
    "hb_export.csv": (handelsbanken, STANDARD),
    "nordbank_latin1.csv": (nordbank, ("booking_date", "value_date", "description", "amount", "balance")),
    "eurobank_debit_credit.csv": (eurobank, ("booking_date", "description", "amount", "currency", "balance")),
    "usbank_mdy.csv": (usbank, PLAIN),
    "direction_tab.txt": (direction, PLAIN),
    "fixed_width.txt": (fixed_width, PLAIN),
    "html_export.xls": (html, PLAIN),
}
BINARY_TRUTHS = {
    "statement.xlsx": ("booking_date", "value_date", "description", "amount", "balance"),
    "statement.ods": PLAIN,
}


def files() -> dict[str, bytes]:
    """Every text file of ``samples/`` that holds transactions, by its path there."""
    every = rows()
    bench = every[:BENCH_ROWS]
    out = {
        "csv/sample.csv": handelsbanken(every),
        "csv/sample.standard.csv": truth(every),
        "bench/truth.csv": handelsbanken(bench),
        "bench/truth.standard.csv": truth(bench),
        "formats/photo_page1.jpg.truth.csv": truth(every[:PHOTO_ROWS]),
    }
    for name, (build, columns) in TEXT_FORMATS.items():
        out |= {f"formats/{name}": build(bench), f"formats/{name}.truth.csv": truth(bench, columns)}
    return out | {f"formats/{name}.truth.csv": truth(bench, columns) for name, columns in BINARY_TRUTHS.items()}


def main(argv: list[str]) -> int:
    built = files()
    if argv == ["--check"]:
        wrong = [name for name, data in built.items() if not _same(HERE / name, data)]
        print(*(f"differs: {name}" for name in wrong), f"{len(built) - len(wrong)} of {len(built)} match", sep="\n")
        return 1 if wrong else 0
    for name, data in built.items():
        (HERE / name).write_bytes(data)
    return 0


def _same(path: Path, data: bytes) -> bool:
    return path.is_file() and path.read_bytes() == data


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
