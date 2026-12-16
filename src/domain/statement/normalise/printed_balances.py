from __future__ import annotations

import itertools
from decimal import Decimal
from typing import TYPE_CHECKING

from domain.kernel.report import Gate

if TYPE_CHECKING:
    from domain.statement.normalise.normalise import Normalised, _Row

PRINTED_BALANCES = "printed_balances"


def lines_newest_first(rows: list[_Row], out: Normalised) -> bool:
    opens, closes = {at for at, _ in out.opening_lines}, {at for at, _ in out.closing_lines}
    n = len(rows)
    return n in opens and 0 not in opens and 0 in closes and n not in closes


def settle_printed(rows: list[_Row], out: Normalised) -> None:
    if not rows:
        return
    first, last = rows[0], rows[-1]
    if first.balance is not None and first.balance - first.amount in out.openings:
        out.opening_balance = out.printed_opening = first.balance - first.amount
    if last.balance is not None and last.balance in out.closings:
        out.closing_balance = out.printed_closing = last.balance


def explaining_openings(rows: list[_Row], out: Normalised) -> set[Decimal]:
    first = rows[0]
    return {o for o in out.openings if first.balance is not None and abs(first.balance - o) == first.amount}


def opening_start(rows: list[_Row], out: Normalised, *, at_top: bool) -> Decimal | None:
    fits = explaining_openings(rows, out)
    if not fits:
        return out.opening_balance
    own = {o for at, o in out.opening_lines if at == (0 if at_top else len(rows))} | (
        fits - {r.balance for r in rows if r.balance is not None}
    )
    proven = fits & own
    return proven.pop() if len(proven) == 1 else None


def _lines_add_up(n: Normalised) -> bool:
    count = len(n.transactions)
    sums = [Decimal(0), *itertools.accumulate(t.amount for t in n.transactions)]
    descending = n.info.source_order == "descending"
    opens, closes = ({(count - at if descending else at, v) for at, v in x} for x in (n.opening_lines, n.closing_lines))
    starts = {v - sums[at] for at, v in opens | closes}
    return len(starts) == 1 and (0, n.printed_opening) in opens and (count, n.printed_closing) in closes


def printed_balance_gates(n: Normalised) -> list[Gate]:
    if not n.transactions:
        return []
    first, last = n.transactions[0], n.transactions[-1]
    wrong = []
    if n.printed_opening is not None and first.balance is not None and first.balance_verified is False:
        wrong.append(f"opening {n.printed_opening} does not lead to the first row's balance {first.balance}")
    if n.printed_closing is not None and last.balance is not None and last.balance != n.printed_closing:
        wrong.append(f"closing {n.printed_closing} is not the last row's balance {last.balance}")
    for name, lines, t in (("opening", n.openings, first), ("closing", n.closings, last)):
        if t.balance is None and len(lines) > 1 and not _lines_add_up(n):
            wrong.append(f"{len(lines)} different {name} balances and no running balance")
    running = {t.balance for t in n.transactions}
    if None not in running:
        stray = len((n.openings - {n.printed_opening} - running) | (n.closings - {n.printed_closing} - running))
        if stray:
            wrong.append(f"{stray} other printed balance(s) match no row")
    return [Gate(name=PRINTED_BALANCES, passed=False, detail="; ".join(wrong))] if wrong else []
