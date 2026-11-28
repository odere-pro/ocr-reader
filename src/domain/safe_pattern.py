"""Bounded-time check for regular expressions written by a model that saw untrusted text. Pure.

CPython's ``re`` backtracks and holds the GIL, so one bad pattern stalls the process. The parse tree is walked with
every path a failing match could retry, as if each part matched any text; a pattern over the step budget is refused.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from importlib import import_module
from typing import Any

MAX_MATCH_CHARS = 200  # callers must cut the searched text to this; every bound below depends on it
STEP_BUDGET = 500_000  # about 200k backtracking choices, counting the work each one costs
_MAX_RANGE = 256  # a wider [a-z] range is taken to match any kind of character

_SPACE, _DIGIT, _LETTER, _OTHER = 1, 2, 4, 8  # kinds of character; re.I never maps one kind to another
_ANY = _SPACE | _DIGIT | _LETTER | _OTHER
_CATEGORY_KINDS = {
    "CATEGORY_SPACE": _SPACE,
    "CATEGORY_DIGIT": _DIGIT,
    "CATEGORY_WORD": _DIGIT | _LETTER,
    "CATEGORY_NOT_WORD": _SPACE | _OTHER,
}  # the other negated categories fall back to _ANY, which is safe

_REPEATS = ("MAX_REPEAT", "MIN_REPEAT")
# The kinds above hold for str patterns under re.I: (?a) would make \W match letters, (?m) gives ^ many places.
_FLAGS = re.IGNORECASE | re.DOTALL | re.UNICODE

_Node = tuple[Any, Any]
# Entry p: how many paths of a failing search reach text position p. Runs share the same 200 characters, so a later
# run has fewer lengths left. Where the end of a part is not known, its first possible place is taken: the cost of
# what follows is linear in the paths and never grows with the position, so that is the worst case.
_Paths = list[int]


class UnsafePatternError(ValueError):
    """The pattern could backtrack too much, or uses a construct whose cost is not bounded here."""


# --------------------------------------------------------------------------- what a node's first character can be


def _kind(code: int) -> int:
    ch = chr(code)
    if ch.isspace():
        return _SPACE
    if ch.isdecimal():
        return _DIGIT
    if not ch.isascii():
        return _LETTER | _OTHER  # re.I matches a few combining marks with letters (U+0345 and iota)
    return _LETTER if ch.isalnum() or ch == "_" else _OTHER


def _class_kinds(items: list[_Node]) -> int:
    kinds = 0
    for opcode, av in items:
        name = str(opcode)
        if name == "LITERAL":
            kinds |= _kind(av)
        elif name == "RANGE" and av[1] - av[0] < _MAX_RANGE:
            for code in range(av[0], av[1] + 1):
                kinds |= _kind(code)
        elif name == "CATEGORY":
            kinds |= _CATEGORY_KINDS.get(str(av), _ANY)
        else:  # NEGATE, wide ranges, anything new
            return _ANY
    return kinds


def _first(nodes: Sequence[_Node]) -> tuple[int, int]:
    """(kinds the first consumed character can be, steps to see that it is none of them); _ANY when nothing need be
    consumed. Optional repeats add their own kinds and the next part decides."""
    kinds, steps = 0, 0
    for node in nodes:
        opcode, av = str(node[0]), node[1]
        if opcode == "AT":
            steps += 1
            continue
        repeat = opcode in _REPEATS
        more, cost = _first(av[2]) if repeat else _first_consuming(opcode, av)
        kinds, steps = kinds | more, steps + cost + repeat
        if not (repeat and av[0] == 0):
            return kinds, steps
    return _ANY, steps


def _first_consuming(opcode: str, av: Any) -> tuple[int, int]:
    if opcode == "LITERAL":
        return _kind(av), 1
    if opcode == "IN":
        return _class_kinds(av), 1 + len(av)
    if opcode == "SUBPATTERN":
        return _first(av[3])
    if opcode == "BRANCH":
        firsts = [_first(option) for option in av[1]]
        kinds = 0
        for kind, _ in firsts:
            kinds |= kind
        return kinds, sum(1 + steps for _, steps in firsts)
    return _ANY, 1


# --------------------------------------------------------------------------- paths after a construct, and its steps


def _moved(paths: _Paths, width: int) -> _Paths:
    width = min(width, len(paths))
    return [0] * width + paths[: len(paths) - width]


def _added(a: _Paths, b: _Paths) -> _Paths:
    return [x + y for x, y in zip(a, b, strict=True)]


def _only(position: int, count: int) -> _Paths:
    return [count if p == position else 0 for p in range(MAX_MATCH_CHARS + 1)]


def _one(_: Any, paths: _Paths) -> tuple[_Paths, int]:
    return _moved(paths, 1), sum(paths)


def _char_class(items: list[_Node], paths: _Paths) -> tuple[_Paths, int]:
    return _moved(paths, 1), sum(paths) * (1 + len(items))


def _at(av: Any, paths: _Paths) -> tuple[_Paths, int]:
    total = sum(paths)
    if str(av).startswith("AT_BEGINNING"):
        return _only(0, paths[0]), total
    if str(av).startswith("AT_END"):  # at the end, or before a last line break: one character left at most
        return _only(MAX_MATCH_CHARS - 1, total), total
    return paths, total


def _sequence(nodes: Sequence[_Node], paths: _Paths) -> tuple[_Paths, int]:
    steps = 0
    for i, node in enumerate(nodes):
        after, cost = _node(node, paths)
        rest = nodes[i + 1 :]
        if rest and _one_length_fits(node, rest):
            cost += sum(after) * _first(rest)[1]
            after = _moved(paths, int(node[1][0]))
        paths, steps = after, steps + cost
        if steps > STEP_BUDGET:  # also keeps the counts small
            raise UnsafePatternError("too many ways to match")
    return paths, steps


def _one_length_fits(node: _Node, rest: Sequence[_Node]) -> bool:
    """A run such as ``\\d+`` whose next part cannot start with the run's own characters has one length that fits."""
    if str(node[0]) not in _REPEATS or len(node[1][2]) != 1:
        return False
    one = node[1][2][0]
    return str(one[0]) in ("LITERAL", "IN") and not _first([one])[0] & _first(rest)[0]


def _branch(av: tuple[Any, list[Any]], paths: _Paths) -> tuple[_Paths, int]:
    out, steps = _only(0, 0), 0
    for option in av[1]:
        after, cost = _sequence(option, paths)
        out, steps = _added(out, after), steps + sum(paths) + cost
    return out, steps


def _group(av: tuple[Any, int, int, Any], paths: _Paths) -> tuple[_Paths, int]:
    if av[1] & ~_FLAGS or av[2]:
        raise UnsafePatternError("an inline flag other than i, s or u")
    return _sequence(av[3], paths)


def _repeat(av: tuple[int, int, Any], paths: _Paths) -> tuple[_Paths, int]:
    low, high, body = int(av[0]), int(av[1]), av[2]
    if high <= 1:
        after, cost = _sequence(body, paths)
        return (_added(paths, after) if low == 0 else after), cost + sum(paths)
    width = body.getwidth()[0]
    after, body_steps = _sequence(body, _only(0, 1))
    if sum(after) > 1 or width == 0:
        raise UnsafePatternError("a repeat over a part that can match in more than one way or match nothing")
    out, steps = _only(0, 0), 0
    for start, count in enumerate(paths):
        times = min(high, (MAX_MATCH_CHARS - start) // width)
        steps += count * (1 + min(high, times + 1) * body_steps)  # the body that no longer fits is tried too
        for k in range(low, times + 1) if count else ():
            out[start + k * width] += count
    return out, steps


# Keyed by opcode name; anything absent (backreference, lookaround, atomic group, future opcodes) is refused.
_HANDLERS: dict[str, Callable[[Any, _Paths], tuple[_Paths, int]]] = {
    "LITERAL": _one,
    "NOT_LITERAL": _one,
    "ANY": _one,
    "AT": _at,
    "IN": _char_class,
    "BRANCH": _branch,
    "SUBPATTERN": _group,
    "MAX_REPEAT": _repeat,
    "MIN_REPEAT": _repeat,
}


def _node(node: _Node, paths: _Paths) -> tuple[_Paths, int]:
    opcode, av = node
    handler = _HANDLERS.get(str(opcode))
    if handler is None:
        raise UnsafePatternError(f"unsupported construct {opcode}")
    return handler(av, paths)


# --------------------------------------------------------------------------- whole pattern


def _always_matches(node: _Node) -> bool:
    return str(node[0]) in _REPEATS and node[1][0] == 0


def _search_steps(tree: Any) -> int:
    """Steps of ``search()`` in the worst case: the pattern tried at every position it can start from."""
    if tree.state.flags & ~_FLAGS:
        raise UnsafePatternError("an inline flag other than i, s or u")
    nodes = list(tree)
    tail = 0
    while nodes and _always_matches(nodes[-1]):  # cannot fail, so it runs once and is never retried
        tail += _node(nodes.pop(), _only(0, 1))[1]
    return _sequence(nodes, [1] * (MAX_MATCH_CHARS + 1))[1] + tail + MAX_MATCH_CHARS


def check_pattern(pattern: str) -> None:
    """Raise when ``search()`` with ``re.I`` over MAX_MATCH_CHARS characters could take too long, or on bad syntax."""
    try:
        # Private API, used here only: if an interpreter changes it, patterns are refused, not guessed at.
        parser: Any = import_module("re._parser")
        steps = _search_steps(parser.parse(pattern, re.IGNORECASE))
    except (UnsafePatternError, re.error, OverflowError, RecursionError):
        raise
    except Exception as exc:
        raise UnsafePatternError(f"cannot analyse: {type(exc).__name__}") from exc
    if steps > STEP_BUDGET:
        raise UnsafePatternError("too many ways to match")
