from __future__ import annotations

from collections.abc import Hashable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from devkit_evals.runner import Count

Row = Mapping[str, str]
FIELD_METRICS = {
    "amount": "amounts_exact",
    "booking_date": "booking_date_exact",
    "value_date": "value_date_exact",
    "description": "description_exact",
    "reference": "reference_exact",
    "balance": "balance_exact",
}
NUMERIC = frozenset({"amount", "balance"})
KEY = ("booking_date", "amount")


def cell(row: Row, column: str) -> Hashable:
    text = row.get(column) or ""
    if column not in NUMERIC:
        return text
    try:
        return Decimal(text)
    except InvalidOperation:
        return text


@dataclass(frozen=True)
class Pairing:
    pairs: tuple[tuple[int, int], ...]
    missing: int
    extra: int


def _cells(rows: Sequence[Row], columns: Sequence[str]) -> list[tuple[Hashable, ...]]:
    return [tuple(cell(r, c) for c in columns) for r in rows]


def _distance(a: tuple[Hashable, ...], b: tuple[Hashable, ...]) -> int:
    return sum(x != y for x, y in zip(a, b, strict=True))


def _take(ranked: list[tuple[int, int, int, int]], pairs: list[tuple[int, int]]) -> None:
    used_got, used_want = {g for g, _ in pairs}, {w for _, w in pairs}
    for _, _, g, w in sorted(ranked):
        if g not in used_got and w not in used_want:
            used_got.add(g)
            used_want.add(w)
            pairs.append((g, w))


def pair_rows(got: Sequence[Row], want: Sequence[Row], columns: Sequence[str]) -> Pairing:
    a, e = _cells(got, columns), _cells(want, columns)
    ka, ke = _cells(got, KEY), _cells(want, KEY)
    near = len(columns) // 2
    pairs: list[tuple[int, int]] = []
    ranked = [(_distance(x, y), abs(g - w), g, w) for g, x in enumerate(a) for w, y in enumerate(e)]
    _take([r for r in ranked if ka[r[2]] == ke[r[3]]], pairs)
    _take([r for r in ranked if r[0] <= near], pairs)
    return Pairing(tuple(sorted(pairs)), len(want) - len(pairs), len(got) - len(pairs))


def field_counts(
    got: Sequence[Row], want: Sequence[Row], columns: Sequence[str], pairing: Pairing
) -> dict[str, tuple[Count, int]]:
    total = len(pairing.pairs) + pairing.missing + pairing.extra
    found: dict[str, tuple[Count, int]] = {}
    for column in (c for c in FIELD_METRICS if c in columns):
        hits = sum(cell(got[g], column) == cell(want[w], column) for g, w in pairing.pairs)
        found[column] = (Count(hits, total), len(pairing.pairs) - hits)
    return found
