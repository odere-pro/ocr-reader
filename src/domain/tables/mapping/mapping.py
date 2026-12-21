from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from functools import cache, lru_cache
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from domain.kernel.values import parse_date
from domain.tables.document import SourceTable

FIELDS = (
    "booking_date",
    "value_date",
    "description",
    "amount",
    "debit",
    "credit",
    "direction",
    "currency",
    "balance",
    "counterparty",
    "reference",
    "bank_reference",
)

ALIASES: dict[str, tuple[str, ...]] = {
    "booking_date": (
        "Reskontradatum", "Reskontradag", "Bokföringsdatum", "Bokföringsdag", "Bokf.dag", "Bokförd", "Bokføringsdato",
        "Bokført", "Bogføringsdato", "Bogført", "Buchungstag", "Buchungsdatum", "Kirjauspäivä", "Booking date",
        "Booked", "Posting date", "Posted date", "Completed Date", "Date", "Datum", "Dato",
        "Fecha", "Date comptable", "Boekingsdatum", "Data księgowania", "Дата проводки",
    ),
    "value_date": (
        "Transaktionsdatum", "Transaktionsdag", "Trans.dag", "Valutadag", "Köpdatum", "Rentedato",
        "Valuteringsdato", "Rentedag", "Wertstellung", "Valutadatum", "Arvopäivä", "Value date",
        "Transaction date", "Started Date", "Fecha valor", "Date de valeur",
    ),
    "description": (
        "Text", "Beskrivning", "Specifikation", "Transaktion", "Rubrik", "Tekst", "Beskrivelse", "Forklaring",
        "Buchungstext", "Verwendungszweck", "Selitys", "Description", "Details", "Narrative", "Transaction",
        "Concepto", "Libellé", "Omschrijving", "Opis", "Призначення платежу",
    ),
    "amount": (
        "Belopp", "Belopp SEK", "Beløp", "Beløb", "Betrag", "Summa", "Määrä", "Amount", "Transaction amount", "Sum",
        "Importe", "Montant", "Bedrag", "Kwota", "Сума",
    ),
    "debit": (
        "Debet", "Uttag", "Ut", "Ut av konto", "Ut fra konto", "Debit",
        "Withdrawal", "Withdrawals", "Money out", "Paid out", "Soll", "Cargo", "Débit", "Af",
    ),
    "credit": (
        "Kredit", "Insättning", "In", "Inn", "Inn på konto", "Inn til konto", "Credit",
        "Deposit", "Deposits", "Money in", "Paid in", "Haben", "Abono", "Crédit", "Bij",
    ),
    "direction": ("D/C", "DR/CR", "Cr/Dr", "D/K", "Debet/Kredit", "Debit/Credit", "Soll/Haben"),
    "currency": ("Valuta", "Currency", "Währung", "Valuutta", "Ccy"),
    "balance": (
        "Saldo", "Bokfört saldo", "Behållning", "Balance", "Running balance", "Kontostand", "Saldo efter",
        "Solde", "Залишок",
    ),
    "counterparty": (
        "Mottagare", "Avsändare", "Motpart", "Betalningsmottagare", "Counterparty", "Payee", "Payer",
        "Beneficiary", "Merchant", "Empfänger", "Auftraggeber", "Mottaker", "Modtager",
    ),
    "reference": (
        "Meddelande", "Referens", "Reference", "OCR", "OCR-nummer", "Message", "Notering", "Kommentar", "Note",
        "Notes", "Referanse", "KID", "Referenz",
    ),
    "bank_reference": (
        "Bank reference", "Verifikationsnummer", "Voucher number", "FITID", "Arkivreferens", "Arkivreferanse",
        "Archive reference",
    ),
}  # fmt: skip
DEBIT_MARKERS = ("d", "dr", "debet", "debit", "ut", "out", "s", "soll", "-")


def norm_header(text: str) -> str:
    return re.sub(r"[\W_]", "", unicodedata.normalize("NFC", text).lower())


def _tokens(text: str) -> str:
    return "_" + "_".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFC", text).lower())) + "_"


def edit_distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def within_edit_distance(a: str, b: str, k: int) -> bool:
    if abs(len(a) - len(b)) > k:
        return False
    if len(a) > len(b):
        a, b = b, a
    big = k + 1
    prev = [j if j <= k else big for j in range(len(b) + 1)]
    for i, ca in enumerate(a, 1):
        lo, hi = max(1, i - k), min(len(b), i + k)
        cur = [big] * (len(b) + 1)
        if i <= k:
            cur[0] = i
        for j in range(lo, hi + 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != b[j - 1]), big)
        if min(cur[lo - 1 : hi + 1]) > k:
            return False
        prev = cur
    return prev[-1] <= k


def header_signature(header: list[str]) -> str:
    return hashlib.sha256("|".join(norm_header(h) for h in header).encode()).hexdigest()[:16]


class ColumnMapping(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "description": (
                "Target for each source column, by position, plus format hints. Also the model's output contract."
            )
        }
    )
    header: list[str]
    targets: list[str] = Field(description="Same length as header: a standard field, 'extra' or 'ignore'.")
    date_formats: dict[str, str] = Field(default_factory=dict, description="Field → strptime pattern hint.")
    decimal_mark: Literal[",", "."] | None = None
    debit_markers: list[str] = Field(default_factory=lambda: list(DEBIT_MARKERS))
    method: Literal["alias", "profile", "model"] = "alias"

    def index(self, target: str) -> int | None:
        return self.targets.index(target) if target in self.targets else None

    @property
    def sign_convention(self) -> str:
        if "amount" in self.targets:
            return "direction" if "direction" in self.targets else "signed"
        return "debit_credit"

    def problems(self) -> list[str]:
        out = []
        if len(self.targets) != len(self.header):
            out.append(f"targets has {len(self.targets)} entries for {len(self.header)} columns")
        bad = [t for t in self.targets if t not in FIELDS and t not in ("extra", "ignore")]
        if bad:
            out.append(f"unknown targets {bad}")
        dupes = {t for t in self.targets if t in FIELDS and self.targets.count(t) > 1}
        if dupes:
            out.append(f"fields mapped twice: {sorted(dupes)}")
        if "booking_date" not in self.targets:
            out.append("no booking_date column")
        if "description" not in self.targets:
            out.append("no description column")
        if "amount" not in self.targets and not ({"debit", "credit"} & set(self.targets)):
            out.append("no amount (or debit/credit) column")
        if "direction" in self.targets and "amount" not in self.targets:
            out.append("a direction (D/C) column needs an amount column; debit/credit are separate money columns")
        if "amount" in self.targets and {"debit", "credit"} & set(self.targets):
            out.append("use either one amount column or debit/credit columns, not both")
        return out


@cache
def _alias_keys(tokens: bool) -> dict[str, tuple[str, ...]]:
    form = _tokens if tokens else norm_header
    return {f: tuple(form(a) for a in ALIASES[f]) for f in FIELDS}


@cache
def _typo_index() -> dict[int, list[tuple[str, frozenset[str], int]]]:
    out: dict[int, list[tuple[str, frozenset[str], int]]] = {}
    for key in dict.fromkeys(k for keys in _alias_keys(False).values() for k in keys):
        if len(key) >= 5:
            out.setdefault(len(key), []).append((key, frozenset(key), 1 if len(key) < 9 else 2))
    return out


@lru_cache(maxsize=8192)
def _typo_keys(h: str) -> frozenset[str]:
    if len(h) < 5:
        return frozenset()
    letters = frozenset(h)
    index = _typo_index()
    return frozenset(
        key
        for n in range(len(h) - 2, len(h) + 3)
        for key, chars, k in index.get(n, ())
        if abs(n - len(h)) <= k and len(chars - letters) <= k and within_edit_distance(h, key, k)
    )


@cache
def _token_keys() -> tuple[frozenset[str], int]:
    keys = frozenset(k for ks in _alias_keys(True).values() for k in ks if len(k) >= 6)
    return keys, max(k.count("_") - 1 for k in keys)


def _contained_keys(tokens: str) -> set[str]:
    keys, longest = _token_keys()
    words = tokens.strip("_").split("_")
    runs = ("_" + "_".join(words[i:j]) + "_" for i in range(len(words)) for j in range(i + 1, i + longest + 1))
    return {r for r in runs if r in keys}


def _match(
    normed: list[str], targets: list[str | None], taken: set[str], hits: list[set[str] | frozenset[str]], tokens: bool
) -> None:
    cells: dict[str, list[int]] = {}
    for i, names in enumerate(hits):
        if normed[i] and targets[i] is None:
            for name in names:
                cells.setdefault(name, []).append(i)
    if not cells:
        return
    for f, keys in _alias_keys(tokens).items():
        if f in taken:
            continue
        idx = next((i for key in keys for i in cells.get(key, ()) if targets[i] is None), None)
        if idx is not None:
            targets[idx] = f
            taken.add(f)


def _matched_targets(header: tuple[str, ...]) -> tuple[str | None, ...]:
    normed = [norm_header(h) for h in header]
    targets: list[str | None] = [None] * len(header)
    taken: set[str] = set()
    _match(normed, targets, taken, [{n} for n in normed], tokens=False)
    _match(normed, targets, taken, [_typo_keys(n) for n in normed], tokens=False)
    _match(normed, targets, taken, [_contained_keys(_tokens(h)) for h in header], tokens=True)
    if "booking_date" not in taken and "value_date" in taken:
        targets[targets.index("value_date")] = "booking_date"
    return tuple(targets)


@lru_cache(maxsize=4096)
def _alias_targets(header: tuple[str, ...]) -> tuple[str, ...] | None:
    targets = _matched_targets(header)
    final = tuple(t if t else ("extra" if header[i].strip() else "ignore") for i, t in enumerate(targets))
    return None if ColumnMapping(header=list(header), targets=list(final)).problems() else final


def alias_gaps(header: list[str]) -> list[str]:
    targets = _matched_targets(tuple(header))
    if not targets or None in targets:
        return []
    return ColumnMapping(header=list(header), targets=[t for t in targets if t]).problems()


def alias_mapping(header: list[str]) -> ColumnMapping | None:
    targets = _alias_targets(tuple(header))
    return None if targets is None else ColumnMapping(header=list(header), targets=list(targets), method="alias")


def retype_currency_dates(mapping: ColumnMapping, rows: list[list[str]]) -> ColumnMapping:
    i = mapping.index("currency")
    if i is None or "value_date" in mapping.targets:
        return mapping
    cells = [c for row in rows if i < len(row) and (c := row[i].strip())]
    if not cells or any(parse_date(c) is None for c in cells):
        return mapping
    targets = ["value_date" if t == "currency" else t for t in mapping.targets]
    return mapping.model_copy(update={"targets": targets})


@dataclass
class RawRow:
    values: dict[str, str]
    extra: dict[str, str]
    page: int
    row: int
    text: str = ""
    cells: tuple[str, ...] = ()


@dataclass
class Applied:
    rows: list[RawRow] = field(default_factory=list)
    merged_lines: int = 0
    repeated_headers: int = 0


def apply_mapping(
    tables: list[SourceTable], mapping: ColumnMapping, applied: Applied | None = None, *, join_wrapped: bool = True
) -> Applied:
    out = applied or Applied()
    head_norm = [norm_header(h) for h in mapping.header]
    key_fields = {"booking_date", "value_date", "amount", "debit", "credit", "balance"}
    for table in tables:
        for offset, cells in enumerate(table.rows):
            cells = list(cells) + [""] * (len(mapping.header) - len(cells))
            if [norm_header(c) for c in cells[: len(head_norm)]] == head_norm:
                out.repeated_headers += 1
                continue
            values: dict[str, str] = {}
            extra: dict[str, str] = {}
            for i, target in enumerate(mapping.targets):
                value = cells[i].strip() if i < len(cells) else ""
                if target in FIELDS:
                    values[target] = value
                elif target == "extra" and value:
                    extra[mapping.header[i] or f"column_{i + 1}"] = value
            if not any(values.get(f) for f in key_fields):
                text = " ".join(v for f, v in values.items() if v and f in ("description", "counterparty", "reference"))
                if text and out.rows and join_wrapped:
                    prev = out.rows[-1]
                    prev.values["description"] = f"{prev.values.get('description', '')} {text}".strip()
                    out.merged_lines += 1
                continue
            out.rows.append(
                RawRow(
                    values=values,
                    extra=extra,
                    page=table.page,
                    row=table.row_number(offset),
                    text=" | ".join(c for c in cells if c.strip()),
                    cells=tuple(c.strip() for c in cells[: len(mapping.header)]),
                )
            )
    return out
