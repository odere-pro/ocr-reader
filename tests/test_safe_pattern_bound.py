"""The step bound is checked against a backtracking matcher that counts every step it takes on short texts."""

from __future__ import annotations

import random
import re
import warnings
from collections.abc import Callable
from importlib import import_module
from typing import Any

import pytest

from domain import safe_pattern

from .test_safe_pattern import _random_pattern

CHARS = 12
"""The text is cut for this test, so an exhaustive backtracking run stays short."""
ATOMS = ["a", ".", r"\w", r"\s", r"\W", "[ab]", "[^b]", r"\d", "$", "^", r"\b", "", "X", "1", " ", "-"]
ALPHABETS = ["a", "ab", "a ", "a1", "1-", "ab1 -X\n", "a\n"]
_WORD = re.compile(r"\w")


class _Matcher:
    """Greedy, depth-first, no shortcuts: what ``re`` does, without its optimisations."""

    def __init__(self, text: str) -> None:
        self.text, self.steps = text, 0

    def search(self, nodes: list[Any]) -> bool:
        return any(self.match(nodes, start, lambda _: True) for start in range(len(self.text) + 1))

    def match(self, nodes: list[Any], at: int, then: Callable[[int], bool]) -> bool:
        if not nodes:
            return then(at)
        op, av = str(nodes[0][0]), nodes[0][1]

        def follow(q: int) -> bool:
            return self.match(nodes[1:], q, then)

        if op in ("LITERAL", "NOT_LITERAL", "ANY", "IN"):
            self.steps += 1 + (len(av) if op == "IN" else 0)
            return at < len(self.text) and self._char(op, av, self.text[at]) and follow(at + 1)
        self.steps += op != "SUBPATTERN" and op != "BRANCH"
        if op == "AT":
            return self._at(str(av), at) and follow(at)
        if op == "SUBPATTERN":
            return self.match(list(av[3]), at, follow)
        if op == "BRANCH":
            return any(self._option(list(option), at, follow) for option in av[1])
        return self._repeat(av, op == "MAX_REPEAT", at, follow)

    def _option(self, nodes: list[Any], at: int, follow: Callable[[int], bool]) -> bool:
        self.steps += 1
        return self.match(nodes, at, follow)

    def _repeat(self, av: Any, greedy: bool, at: int, follow: Callable[[int], bool]) -> bool:
        low, high, body = int(av[0]), int(av[1]), list(av[2])

        def loop(done: int, q: int) -> bool:
            def more() -> bool:
                return done < high and self.match(body, q, lambda r: (r > q or done < low) and loop(done + 1, r))

            if done < low:
                return more()
            return (more() or follow(q)) if greedy else (follow(q) or more())

        return loop(0, at)

    def _char(self, op: str, av: Any, ch: str) -> bool:
        if op == "IN":
            return any(self._item(i, ch) for i in av if str(i[0]) != "NEGATE") != (str(av[0][0]) == "NEGATE")
        if op == "ANY":
            return ch != "\n"
        return (ch.lower() == chr(av).lower()) == (op == "LITERAL")

    @staticmethod
    def _item(item: Any, ch: str) -> bool:
        op, av = str(item[0]), str(item[1])
        if op == "LITERAL":
            return ch.lower() == chr(item[1]).lower()
        kinds = {"SPACE": ch.isspace(), "DIGIT": ch.isdecimal(), "WORD": bool(_WORD.match(ch))}
        name = av.removeprefix("CATEGORY_")
        return kinds[name.removeprefix("NOT_")] != name.startswith("NOT_")

    def _at(self, name: str, at: int) -> bool:
        if name.startswith("AT_BEGINNING"):
            return at == 0
        if name == "AT_END":
            return self.text[at:] in ("", "\n")
        before, after = self.text[max(at - 1, 0) : at], self.text[at : at + 1]
        return bool(_WORD.match(before)) != bool(_WORD.match(after))


@pytest.mark.req("REQ-25")
def test_no_search_takes_more_steps_than_its_bound(monkeypatch):
    """Odd but valid syntax raises a warning."""
    monkeypatch.setattr(safe_pattern, "MAX_MATCH_CHARS", CHARS)
    monkeypatch.setattr(safe_pattern, "STEP_BUDGET", 5_000)
    parser: Any = import_module("re._parser")
    rng, checked = random.Random(11), 0  # noqa: S311  # test data, not security
    while checked < 1_500:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            pattern = _random_pattern(rng, ATOMS, ["(", "(?:"])
            try:
                tree = parser.parse(pattern, re.I)
                bound = safe_pattern._search_steps(tree)
            except (safe_pattern.UnsafePatternError, re.error):
                continue
        if bound > safe_pattern.STEP_BUDGET:
            continue
        checked += 1
        alphabet = rng.choice(ALPHABETS)
        text = "".join(rng.choice(alphabet) for _ in range(CHARS - 1)) + rng.choice("!\nX-a")
        matcher = _Matcher(text)
        matcher.search(list(tree))
        assert matcher.steps <= bound, f"{pattern!r} on {text!r}: {matcher.steps} steps, bound {bound}"


@pytest.mark.req("REQ-25")
@pytest.mark.parametrize("pattern", [r"(?:\w*x{13})+", r"\w{0,9}1{2}", r"\w+\W", r"a* {2}", r"[^b]{3,}-", r"\w*\w*X"])
def test_the_bound_is_not_below_the_worst_text_of_a_known_pattern(monkeypatch, pattern):
    monkeypatch.setattr(safe_pattern, "MAX_MATCH_CHARS", CHARS)
    parser: Any = import_module("re._parser")
    tree = parser.parse(pattern, re.I)
    bound = safe_pattern._search_steps(tree)
    for text in ("a" * CHARS, "a" * (CHARS - 1) + "x", "1" * CHARS, "a1" * 6):
        matcher = _Matcher(text)
        matcher.search(list(tree))
        assert matcher.steps <= bound
