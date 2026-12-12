"""Gates: nothing is "done" without proof. Every result, from any path, is checked the same way."""

from __future__ import annotations

import itertools
import re
from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from decimal import Decimal
from typing import TYPE_CHECKING

from domain.document import DocPage, SourceTable
from domain.input_quality import LOW_DPI as LOW_DPI  # re-exported: readers
from domain.input_quality import PageQuality, input_quality_gate, zoom_skip_reason
from domain.left_out import ROWS_LEFT_OUT, left_out_gates
from domain.mapping import ColumnMapping, RawRow, apply_mapping
from domain.markdown_tables import find_tables
from domain.normalise import Normalised
from domain.printed_balances import PRINTED_BALANCES, printed_balance_gates
from domain.report import Gate
from domain.statement_gates import MULTI_ACCOUNT, STATEMENTS_DISTINCT, distinct_gates, multi_account_gates

if TYPE_CHECKING:
    from domain.recipe import RecipeRun

# Up to two leading tokens with a digit (a reference like "2021-123456") may stand before the date; words may not.
_TXN_DATE = re.compile(r"(?:\S*\d\S*\s+){0,2}?(?<!\d)\d{2,4}[-./]\d{1,2}[-./]\d{1,4}(?!\d)")
_TXN_AMOUNT = re.compile(r"[-−]?\d[\d  .,']*[.,]\d{2}(?!\d)")  # noqa: RUF001  intentional: Unicode minus/dash/space variants are parsed on purpose


def count_transaction_lines(text: str) -> int:
    """Lines in a PDF text layer that look like a transaction: start with a date (or a reference and a date) and
    carry an amount after it."""
    count = 0
    for line in text.splitlines():
        s = line.strip()
        m = _TXN_DATE.match(s)
        if m and _TXN_AMOUNT.search(s[m.end() :]):
            count += 1
    return count


MODEL_ROWS = "model_rows_verified"
# Gates about reading the document (a better recipe can't fix these; a re-read or a person can).
READING_GATES = frozenset(
    {
        "all_pages_read",
        "page_checks",
        "input_quality",
        "ocr_cross_read",
        MODEL_ROWS,
        MULTI_ACCOUNT,
        STATEMENTS_DISTINCT,
        PRINTED_BALANCES,
        ROWS_LEFT_OUT,
    }
)


def sum_verified(n: Normalised) -> bool | None:
    """Printed opening + sum of amounts = printed closing; None when the statement does not print both."""
    if n.printed_opening is None or n.printed_closing is None or not n.transactions:
        return None
    return n.printed_opening + sum((t.amount for t in n.transactions), Decimal(0)) == n.printed_closing


def evaluate(
    n: Normalised,
    *,
    source_lines: int | None = None,
    failed_pages: int = 0,
    page_warnings: list[str] | None = None,
    model_pages: AbstractSet[int] = frozenset(),
) -> list[Gate]:
    tx = n.transactions
    gates = [
        Gate(name="rows_found", passed=bool(tx), detail=f"{len(tx)} transaction(s)"),
        Gate(
            name="no_parse_errors",
            passed=not n.parse_errors,
            detail="; ".join(n.parse_errors[:5]) if n.parse_errors else "",
        ),
    ]
    bc = n.balance_check
    if bc.pass_rate is None:
        gates.append(Gate(name="balance_chain", passed=True, applicable=False, detail="no balance column"))
    else:
        gates.append(
            Gate(
                name="balance_chain",
                passed=bc.breaks == 0,
                detail=f"{bc.breaks} break(s): " + "; ".join(bc.details[:5]) if bc.breaks else "",
            )
        )
    if n.printed_opening is not None and n.printed_closing is not None and tx:
        total = sum((t.amount for t in tx), Decimal(0))
        expected = n.printed_opening + total
        gates.append(
            Gate(
                name="opening_plus_sum_is_closing",
                passed=expected == n.printed_closing,
                detail=""
                if expected == n.printed_closing
                else f"opening {n.printed_opening} + sum {total} = {expected}, printed closing {n.printed_closing}",
            )
        )
    else:
        gates.append(
            Gate(
                name="opening_plus_sum_is_closing",
                passed=True,
                applicable=False,
                detail="opening/closing balance not printed",
            )
        )
    gates += printed_balance_gates(n)
    is_total, is_chain = sum_verified(n) is True, chain_verified(n)
    gates += left_out_gates(n, sum_proven=is_total, chain_proven=is_chain, model_pages=model_pages)
    gates.append(
        Gate(
            name="signs_verified",
            passed=n.unverified_signs == 0,
            detail=""
            if n.unverified_signs == 0
            else "row 1 sign could not be verified without opening balance (unsigned amounts)",
        )
    )
    dc = n.date_check
    gates.append(
        Gate(
            name="dates",
            passed=dc.flagged == 0,
            detail=f"{dc.flagged} date(s) flagged: " + "; ".join(dc.details[:5]) if dc.flagged else "",
        )
    )
    if source_lines is None:
        gates.append(Gate(name="row_count", passed=True, applicable=False, detail="no independent line count"))
    else:
        ok = source_lines == len(tx)
        gates.append(
            Gate(
                name="row_count",
                passed=ok,
                detail="" if ok else f"{source_lines} transaction line(s) in the source, {len(tx)} rows read",
            )
        )
    gates.append(
        Gate(
            name="all_pages_read",
            passed=failed_pages == 0,
            detail=f"{failed_pages} page(s) could not be read" if failed_pages else "",
        )
    )
    warnings = page_warnings or []
    gates.append(Gate(name="page_checks", passed=not warnings, detail="; ".join(warnings[:5])))
    return gates


def failures(gates: list[Gate]) -> list[str]:
    return [f"{g.name}: {g.detail}" if g.detail else g.name for g in gates if not g.passed]


# ------------------------------------------------------------------ the zoomed reading

TEXT_FIELDS = ("booking_date", "value_date", "description", "counterparty", "reference", "bank_reference")
MONEY_FIELDS = ("amount", "debit", "credit", "direction", "balance")


def band_key(page: int, band: int) -> str:
    """Job debug file with zoomed band ``band`` (0-based) of a page the model read from its image alone."""
    return f"debug/band-{band}-{page:03d}.md"


def vote_key(page: int) -> str:
    """Job debug file listing the cells a page's readings disagreed on (``reading_vote``)."""
    return f"debug/vote-{page:03d}.md"


_COLUMN = re.compile(r"\bcolumn (\d+):")


def vote_problems(debug: Mapping[str, str], page: int, mapping: ColumnMapping | None = None) -> list[str]:
    """The page's vote record, one disagreement per line: a voted page was not read unanimously. ``mapping`` names
    each column by its field ("column 3" → "description")."""

    def field(m: re.Match[str]) -> str:
        c = int(m.group(1)) - 1
        return f"{mapping.targets[c]}:" if mapping and c < len(mapping.targets) else m.group(0)

    lines = debug.get(vote_key(page), "").splitlines()
    return [f"page {page}: readings differ, {_COLUMN.sub(field, line)}" for line in lines if line]


def band_readings(debug: Mapping[str, str], page: int) -> list[str]:
    """The page's zoomed reading, band by band; empty when it is missing (all bands are kept, or none)."""
    keys = itertools.takewhile(lambda key: key in debug, (band_key(page, k) for k in range(9)))
    return [debug[key] for key in keys]


def chain_verified(n: Normalised) -> bool:
    return n.balance_check.pass_rate is not None and n.balance_check.breaks == 0


MODEL_METHODS = frozenset({"ocr", "ocr+text_layer"})


def model_rows_gate(n: Normalised, row_pages: AbstractSet[int], pages: list[DocPage]) -> Gate:
    """Rows the model read need math that verifies their amounts: a passing balance chain or a passing printed
    opening + sum = closing. Without either, a misread amount would end as a plain ``ok`` (ADR 0001). Rows read by
    code (sheet, text layer, bank file) are unchanged: their cells are the source's own characters."""
    model_pages = sorted({p.number for p in pages if p.method in MODEL_METHODS} & row_pages)
    if not model_pages:
        return Gate(name=MODEL_ROWS, passed=True, applicable=False, detail="no rows read by the model")
    chain, total = n.balance_check.pass_rate is not None, sum_verified(n)
    if chain_verified(n) or total:
        return Gate(name=MODEL_ROWS, passed=True)
    where = f"{len(n.transactions)} row(s) read by the model (page(s) {', '.join(map(str, model_pages))})"
    if chain or total is not None:
        detail = f"{where}: their balance check failed, so their amounts are not verified"
    else:
        detail = f"{where}: no balance column and no printed opening and closing balance to verify their amounts"
    return Gate(name=MODEL_ROWS, passed=False, detail=detail)


def _rows(tables: list[SourceTable], mapping: ColumnMapping) -> list[RawRow]:
    return apply_mapping([t for t in tables if len(t.header) == len(mapping.header)], mapping).rows


def _cell(field: str, value: str) -> str:
    return "".join(value.split()) if field in MONEY_FIELDS else " ".join(value.split())


def _dated(*rows: RawRow) -> bool:
    return any(ch.isdigit() for r in rows for ch in r.values.get("booking_date", ""))


_KEY = ("booking_date", "amount", "debit", "credit", "balance")


def _key(r: RawRow) -> tuple[str, ...]:
    return tuple(_cell(f, r.values.get(f, "")) for f in _KEY)


def _diffs(x: RawRow, y: RawRow, fields: tuple[str, ...]) -> list[str]:
    """Cells where two readings of one row differ (only whitespace is forgiven). A summary line (no date in either
    reading, e.g. "Utgående saldo") is not a transaction: only its money is compared."""
    return [
        f"row {x.row}: {f} {_cell(f, x.values.get(f, ''))!r} vs {_cell(f, y.values.get(f, ''))!r}"
        for f in fields
        if (f in MONEY_FIELDS or _dated(x, y)) and _cell(f, x.values.get(f, "")) != _cell(f, y.values.get(f, ""))
    ]


def _partners(x: RawRow, rows: list[RawRow], used: set[int], loose: bool) -> list[int]:
    """Unused rows with ``x``'s key (booking date, amount, balance); ``loose`` (money verified by the chain): the
    same booking date and amount or balance, so a misread amount in one band still aligns."""
    free = [i for i, y in enumerate(rows) if i not in used]
    exact = [i for i in free if _key(rows[i]) == _key(x)]
    if exact or not loose:
        return exact
    date, *money = _key(x)
    return [
        i
        for i in free
        if (k := _key(rows[i]))[0] == date and any(a == b != "" for a, b in zip(k[1:], money, strict=True))
    ]


def zoom_diffs(
    first: list[SourceTable], bands: list[list[SourceTable]], mapping: ColumnMapping, fields: tuple[str, ...]
) -> list[str]:
    """Disagreements between a page's reading and its zoomed reading (rows of all bands). Each first-reading row is
    aligned on its key, not by order, then its cells compared; a row only one reading has is a disagreement. A row
    read in two overlapping bands needs one copy that agrees."""
    a, b = _rows(first, mapping), [r for band in bands for r in _rows(band, mapping)]
    used: set[int] = set()
    out = []
    for x in a:
        same = _partners(x, b, used, "amount" not in fields)
        if not same:
            out.append(f"row {x.row}: not in the zoomed reading ({x.text})")
            continue
        best = min(same, key=lambda i: len(_diffs(x, b[i], fields)))
        used.add(best)
        out += _diffs(x, b[best], fields)
    keys = {_key(x) for x in a}
    return out + [f"zoomed reading only: {y.text}" for i, y in enumerate(b) if i not in used and _key(y) not in keys]


def band_tables(markdown: str, page: int) -> list[SourceTable]:
    """A band's tables. A band below the page's table header has none printed: when the model made the first data row
    the header, that row goes back into the table."""
    out = []
    for t in find_tables(markdown):
        data = any(_TXN_DATE.search(h) or _TXN_AMOUNT.fullmatch(h.strip()) for h in t.header)
        out.append(SourceTable(page=page, index=t.index, header=t.header, rows=[t.header, *t.rows] if data else t.rows))
    return out


def _no_zoom(page: int, quality: Mapping[int, PageQuality]) -> str:
    why = zoom_skip_reason(quality.get(page, PageQuality()))
    return f"page {page}: no zoomed reading" + (f" (not made: {why})" if why else "")


def cross_read_gate(
    run: RecipeRun, pages: list[DocPage], debug: Mapping[str, str], quality: Mapping[int, PageQuality] | None = None
) -> Gate:
    """Each page the model read from its image alone was read again in zoomed bands. Any disagreement on dates,
    description, counterparty or reference (and on money when the balance chain does not verify it) fails. A page
    without a zoomed reading fails too, also when it was skipped because its input fails ``input_quality`` anyway.
    A page whose cells were voted fails on every cell its readings disagreed on, also where the majority
    now matches the zoomed reading: a vote never clears a page."""
    used = {r.page for r in run.applied.rows}
    scanned = [p for p in pages if p.method == "ocr" and p.number in used]
    if not scanned:
        return Gate(name="ocr_cross_read", passed=True, applicable=False, detail="no page read from an image alone")
    fields = TEXT_FIELDS if chain_verified(run.normalised) else TEXT_FIELDS + MONEY_FIELDS
    problems = []
    for p in scanned:
        bands = [band_tables(md, p.number) for md in band_readings(debug, p.number)]
        if not bands:
            problems += [_no_zoom(p.number, quality or {}), *vote_problems(debug, p.number, run.mapping)]
            continue
        problems += [f"page {p.number}: {d}" for d in zoom_diffs(p.tables, bands, run.mapping, fields)]
        problems += vote_problems(debug, p.number, run.mapping)
    detail = f"{len(problems)} disagreement(s) with the zoomed reading: " + "; ".join(problems[:5]) if problems else ""
    return Gate(name="ocr_cross_read", passed=not problems, detail=detail)


def input_gates(
    run: RecipeRun, pages: list[DocPage], debug: Mapping[str, str], quality: Mapping[int, PageQuality]
) -> list[Gate]:
    """Gates on the pages as read: ``input_quality``, ``ocr_cross_read``, ``model_rows_verified`` and, only when they
    fail, ``multi_account`` and ``statements_distinct``."""
    row_pages = {r.page for r in run.applied.rows}
    unverified = {t.source_page for t in run.normalised.transactions if t.balance_verified is not True}
    zoomed = {p.number for p in pages if band_readings(debug, p.number)}
    gate = input_quality_gate(quality, row_pages, row_pages - unverified, zoomed)
    return [
        gate,
        cross_read_gate(run, pages, debug, quality),
        model_rows_gate(run.normalised, row_pages, pages),
        *multi_account_gates(pages, run.normalised.transactions),
        *distinct_gates(
            run.applied.rows,
            run.normalised.transactions,
            pages,
            verified=bool(chain_verified(run.normalised) or sum_verified(run.normalised)),
        ),
    ]
