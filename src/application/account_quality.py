"""The quality of a file with several accounts: one result out of theirs. Pure."""

from __future__ import annotations

from collections.abc import Sequence

from domain.date_checks import MAX_LISTED
from domain.gates import failures
from domain.report import AccountQuality, BalanceCheck, DateCheck, Gate, Quality

MAX_NAMED = 5
"""A gate detail names at most this many accounts."""


def _details(numbered: list[tuple[int, Gate]]) -> str:
    """The details, each with the place of its account. A reader's warning in one may quote a bad line."""
    named = [f"account {i}: {g.detail}" if g.detail else f"account {i}" for i, g in numbered[:MAX_NAMED]]
    more = len(numbered) - len(named)
    return "; ".join(named + ([f"{more} more account(s)"] if more else []))


def merge_gates(accounts: Sequence[Sequence[Gate]]) -> list[Gate]:
    """Every gate of any account, in order: passed when it passed for every account that has it. One that is listed
    only when it fails passes for the others."""
    found: dict[str, list[tuple[int, Gate]]] = {}
    for i, gates in enumerate(accounts, start=1):
        for g in gates:
            found.setdefault(g.name, []).append((i, g))
    out = []
    for name, numbered in found.items():
        failed = [(i, g) for i, g in numbered if not g.passed]
        same = {g.detail for _, g in numbered}
        detail = same.pop() if not failed and len(same) == 1 else _details(failed or numbered)
        is_applicable = any(g.applicable for _, g in numbered)
        out.append(Gate(name=name, passed=not failed, applicable=is_applicable, detail=detail))
    return out


def _listed(details: list[list[str]]) -> list[str]:
    return [f"account {i}: {d}" for i, some in enumerate(details, start=1) for d in some][:MAX_LISTED]


def _merged_balance(checks: list[BalanceCheck]) -> BalanceCheck:
    """Sums. No pass rate when one account has no chain: the others' says nothing about its rows."""
    links, breaks = sum(c.links for c in checks), sum(c.breaks for c in checks)
    is_whole = all(c.pass_rate is not None for c in checks)
    rate = (round(1 - breaks / links, 4) if links else 1.0) if is_whole else None
    return BalanceCheck(links=links, breaks=breaks, pass_rate=rate, details=_listed([c.details for c in checks]))


def _merged_dates(checks: list[DateCheck]) -> DateCheck:
    periods = {(c.period_start, c.period_end) for c in checks}
    start, end = periods.pop() if len(periods) == 1 else (None, None)
    return DateCheck(
        checked=sum(c.checked for c in checks),
        flagged=sum(c.flagged for c in checks),
        period_start=start,
        period_end=end,
        details=_listed([c.details for c in checks]),
    )


def _estimate(parts: list[Quality]) -> float | None:
    """The mean over all rows, so a small account does not hide a large one."""
    sized = [(q.estimated_quality or 0.0, q.rows + q.parse_errors) for q in parts]
    total = sum(n for _, n in sized)
    return round(sum(e * n for e, n in sized) / total, 4) if total else min((e for e, _ in sized), default=None)


def merge_quality(q: Quality, parts: list[Quality]) -> Quality:
    """Fill ``q`` (a file) from the quality of each of its accounts. The entries of ``accounts`` hold no detail: some
    quote the document, and the file's own gates have them already."""
    q.accounts = [
        AccountQuality(
            index=i,
            status="ok" if p.data_verified else "needs_review",
            data_verified=p.data_verified,
            rows=p.rows,
            gates=[g.model_copy(update={"detail": ""}) for g in p.gates],
            review_reasons=[g.name for g in p.gates if not g.passed],
            balance_check=p.balance_check.model_copy(update={"details": []}),
            date_check=p.date_check.model_copy(update={"details": []}),
        )
        for i, p in enumerate(parts)
    ]
    q.rows, q.parse_errors = sum(p.rows for p in parts), sum(p.parse_errors for p in parts)
    q.error_rate = round(q.parse_errors / (q.rows + q.parse_errors), 4) if q.rows + q.parse_errors else 0.0
    q.skipped_lines = sum(p.skipped_lines for p in parts)
    q.balance_check = _merged_balance([p.balance_check for p in parts])
    q.date_check = _merged_dates([p.date_check for p in parts])
    q.gates = merge_gates([p.gates for p in parts])
    q.warnings.extend(f"account {i}: {w}" for i, p in enumerate(parts, start=1) for w in p.warnings)
    q.estimated_quality = _estimate(parts)
    q.review_reasons = failures(q.gates)
    q.data_verified = not q.review_reasons
    return q
