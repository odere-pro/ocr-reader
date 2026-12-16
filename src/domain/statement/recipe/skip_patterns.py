from __future__ import annotations

import re
from collections.abc import Iterable, Sequence

from domain.kernel.report import Gate
from domain.statement.recipe.safe_pattern import UnsafePatternError, check_pattern

MAX_PATTERN_LENGTH = 120
SKIP_PATTERNS = "skip_patterns"
_SHOWN_CHARS = 40


def pattern_problem(pattern: str) -> str | None:
    shown = repr(pattern[:_SHOWN_CHARS])
    if len(pattern) > MAX_PATTERN_LENGTH:
        return f"skip pattern too long: {shown}…"
    try:
        check_pattern(pattern)
        re.compile(pattern, re.I)
    except (re.error, UnsafePatternError, OverflowError, RecursionError) as exc:
        return f"invalid skip pattern {shown}: {exc}"
    return None


def split_patterns(patterns: Iterable[str]) -> tuple[list[str], tuple[str, ...]]:
    judged = [(p, pattern_problem(p)) for p in patterns]
    return [p for p, why in judged if why is None], tuple(why for _, why in judged if why is not None)


def refused_gates(refused: Sequence[str]) -> list[Gate]:
    if not refused:
        return []
    detail = f"{len(refused)} refused, so lines to skip may be rows: " + "; ".join(refused)
    return [Gate(name=SKIP_PATTERNS, passed=False, detail=detail)]
