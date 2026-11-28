"""Printed opening and closing lines of a statement, settled by its running balance. Pure."""

from __future__ import annotations

import itertools
from decimal import Decimal
from typing import TYPE_CHECKING

from domain.report import Gate

if TYPE_CHECKING:
    from domain.normalise import Normalised, _Row

PRINTED_BALANCES = "printed_balances"


def lines_newest_first(rows: list[_Row], out: Normalised) -> bool:
    """Whether the lines stand around the source rows as in a newest-first file: closing above, opening below. Only the
    places count: a direction chosen to fit the values could hide a printed balance that the rows contradict."""
    opens, closes = {at for at, _ in out.opening_lines}, {at for at, _ in out.closing_lines}
    n = len(rows)
    return n in opens and 0 not in opens and 0 in closes and n not in closes


def settle_printed(rows: list[_Row], out: Normalised) -> None:
    """Pages repeat balance lines (carried forward), so of the lines printed, the one the oldest or newest row proves is
    the statement's. Without a running balance nothing proves one: different lines fail the gate."""
    if not rows:
        return
    first, last = rows[0], rows[-1]
    if first.balance is not None and first.balance - first.amount in out.openings:
        out.opening_balance = out.printed_opening = first.balance - first.amount
    if last.balance is not None and last.balance in out.closings:
        out.closing_balance = out.printed_closing = last.balance


def explaining_openings(rows: list[_Row], out: Normalised) -> set[Decimal]:
    """The printed openings the oldest of ``rows`` can follow, by a credit or by a debit."""
    first = rows[0]
    return {o for o in out.openings if first.balance is not None and abs(first.balance - o) == first.amount}


def opening_start(rows: list[_Row], out: Normalised, *, at_top: bool) -> Decimal | None:
    """The opening balance to take the sign of the oldest of ``rows`` from; None when the lines prove no one sign.
    ``at_top``: the source starts with the oldest row. Only a line before the oldest row, or one that is no running
    balance, can be the statement's opening: any other may be carried over from an earlier page."""
    fits = explaining_openings(rows, out)
    if not fits:
        return out.opening_balance
    own = {o for at, o in out.opening_lines if at == (0 if at_top else len(rows))} | (
        fits - {r.balance for r in rows if r.balance is not None}
    )
    proven = fits & own
    return proven.pop() if len(proven) == 1 else None


def _lines_add_up(n: Normalised) -> bool:
    """Whether every line equals the opening plus the rows before its place, and the lines at both ends are used."""
    count = len(n.transactions)
    sums = [Decimal(0), *itertools.accumulate(t.amount for t in n.transactions)]
    descending = n.info.source_order == "descending"
    opens, closes = ({(count - at if descending else at, v) for at, v in x} for x in (n.opening_lines, n.closing_lines))
    starts = {v - sums[at] for at, v in opens | closes}
    return len(starts) == 1 and (0, n.printed_opening) in opens and (count, n.printed_closing) in closes


def printed_balance_gates(n: Normalised) -> list[Gate]:
    """A failed gate when a printed balance contradicts the running balance of the oldest or newest row, or when no
    running balance tells which of several lines is the statement's."""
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
    if None not in running:  # a carried balance is some row's running balance
        stray = len((n.openings - {n.printed_opening} - running) | (n.closings - {n.printed_closing} - running))
        if stray:
            wrong.append(f"{stray} other printed balance(s) match no row")
    return [Gate(name=PRINTED_BALANCES, passed=False, detail="; ".join(wrong))] if wrong else []
