"""Signs of exports that print only positive amounts, taken from the running balance."""

from __future__ import annotations

import itertools
from decimal import Decimal
from typing import TYPE_CHECKING

from domain.printed_balances import explaining_openings, lines_newest_first, opening_start
from domain.values import shows_credit_sign

if TYPE_CHECKING:
    from domain.normalise import Normalised, _Row


def _fits(order: list[_Row], start: Decimal | None) -> tuple[list[tuple[Decimal, _Row]], bool]:
    """(balance change, row) pairs of oldest-first rows, and whether the changes explain at least 90% of amounts."""
    balances = [r.balance for r in order if r.balance is not None]
    before, targets = ([start, *balances], order) if start is not None else (balances, order[1:])
    pairs = [(new - old, t) for (old, new), t in zip(itertools.pairwise(before), targets, strict=True)]
    return pairs, sum(abs(d) == t.amount for d, t in pairs) >= 0.9 * len(pairs)


def fix_unsigned(rows: list[_Row], out: Normalised) -> None:
    """Exports with only positive amounts: take each sign from the balance change, in the date order first. Only an
    opening balance that explains the oldest row gives its sign: a closing balance repeats the newest row's balance."""
    if not rows or any(r.amount < 0 or r.balance is None for r in rows):
        return
    one_day = rows[0].booking == rows[-1].booking
    newest_first = lines_newest_first(rows, out) if one_day else rows[0].booking > rows[-1].booking
    for order in (rows[::-1], rows) if newest_first else (rows, rows[::-1]):
        start = opening_start(order, out, at_top=order[0] is rows[0])
        pairs, fits = _fits(order, start)
        if not fits:
            continue
        first = order[0]
        verified = start is not None and abs(pairs[0][0]) == first.amount
        unknown = one_day and not newest_first and _reads_back(order, pairs, out) if verified else first.amount > 0
        if all(d >= 0 for d, _ in pairs):
            if verified or not one_day:
                out.unverified_signs += unknown and not _sign_clue(rows, out)
                return
            continue  # one day: newest-first debits may explain it too
        for d, t in pairs:
            if d < 0 and (t is not first or verified):
                t.amount = -t.amount
        out.unverified_signs += unknown
        out.info.sign_convention = f"unsigned (signs from balance{'; first row unverified' if unknown else ''})"
        return
    oldest = rows[-1] if newest_first else rows[0]
    out.unverified_signs += oldest.amount > 0 and not _sign_clue(rows, out)  # no order explains the balances


def _reads_back(order: list[_Row], pairs: list[tuple[Decimal, _Row]], out: Normalised) -> bool:
    """Whether the rows of one day read backwards fit the printed balances too, with other signs."""
    back = order[::-1]
    if out.closings and back[-1].balance not in out.closings:
        return False
    signs = {id(t): d > 0 for d, t in pairs}
    for start in explaining_openings(back, out):
        back_pairs, fits = _fits(back, start)
        if fits and any(signs[id(t)] != (d > 0) for d, t in back_pairs):
            return True
    return False


def _sign_clue(rows: list[_Row], out: Normalised) -> bool:
    """Whether a file without negative amounts still writes its signs: in/out columns, a direction word, '+' or CR."""
    return out.info.sign_convention != "signed" or any(shows_credit_sign(r.raw.values.get("amount", "")) for r in rows)
