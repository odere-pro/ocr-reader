"""Skip patterns come from a model that saw untrusted text: none may stall the process."""

from __future__ import annotations

import itertools
import random
import re
import subprocess
import sys
import warnings

import pytest
from pydantic import ValidationError

from adapters.banks.toml_registry import TomlBankRegistry
from adapters.readers import FileReader
from adapters.recipes import MemoryRecipeStore
from adapters.store.memory import MemoryArtifactStore
from application.pipeline import ParseStatementService
from application.ports import ParseOptions, ParseRequest
from domain.document import SourceTable
from domain.recipe import Recipe, RecipeColumn, apply_recipe, fingerprint_for
from domain.safe_pattern import MAX_MATCH_CHARS, UnsafePatternError, check_pattern

HEADER = ["Datum", "Text", "Belopp"]
ATTACKS = [
    r"(a|a)*$",
    r"(a|aa)+$",
    r"((a+))+$",
    r"((a+)b?)+$",
    r"\w*\w*\w*X",
    r"(?:a?){30}a{30}X",
    r"([)]|a+)+$",
    r"(a{1,9})+$",
    "a?" * 28 + "a" * 28,
    "(a|a)" * 23 + "X",
    r"^.*.*.*X",
    r"(?:\b){1000000000}",
    r"(?:){4294967294}",
    r"(a)\1",
    r"(?=a)a",
    r"(?<!a)b",
    r"(?>a+)b",
    r"a*+b",
    r"(?m)^\s*\s*x",
    r"(?m:^a)",
    r"(?a)\W*٣\W*٣\W*٣(?:(?:x|y)|(?:z|q))",
    r"(?a:\W*٣\W*٣\W*٣(?:(?:x|y)|(?:z|q)))",
    r"(?a:\D)*٣",
    r"x(?i:(?a:\W*))é",
    r"(?x) sum ma",
    r"(?-i:summa)",
    r"(a+)+$",
    r"(a*)*b",
    r"(.*a){12}",
    r"(\w+\s+)+saldo",
    r"(\w+\s*)+$",
    r"(?:\w*\w*x{201})+",
    r"^(Total|Sum)\s+.*\s+\d+$",
    r"^(?!\d{4})",
]
r"""Zero-width body: the engine loops the minimum count. ASCII \W takes the letters
and digits of other scripts. The body never fits, but every try of it backtracks.
Three runs share the spaces: over a million ways, 0.02 s on an idle M1.
"""
LEGITIMATE = [
    r"^\s*(ing|utg)ående\s+saldo",
    r"^\s*\d{1,4}\s*$",
    r"(?:saldo\s+)?total",
    r"^\s*summa\b",
    r"^\s*total\s*:?\s*$",
    r".*saldo.*",
    r"^\s*sida\s+\d+\s+av\s+\d+",
    r"^(ingående|utgående|opening|closing)\s+(saldo|balance)\b",
    r"brought forward|carried forward",
    r"^[-=_\s]+$",
    r"(?i)^\s*summa\b",
    r"(?s)^total.*",
    r"^(?i:saldo)\b",
    r"(?u)total",
    r"^\s*Total.*$",
    r"(?i)opening balance|closing balance",
    r"^Page \d+ of \d+$",
    r"^\s*Total\b.*\d+[.,]\d{2}\s*$",
    r"^\d{1,3}(\s\d{3})*,\d{2}$",
    r".*(total|summa|saldo).*",
    r"\bSaldo\b.*\d{2}[.,]\d{2}",
    r"\s*(saldo|balance)\s*$",
    r"balance\s*(brought|carried)\s*(forward|down)",
]
"""A checker that assumed every run could take the whole text would refuse these patterns."""
SLOWEST_ACCEPTED = [
    r"(\w{0,200}[ab]{2})??X",
    r"([^b])+\W.{0,3}\S?",
    r" *\W??é??X",
    r"^.+?[^b]{5,40}[^b]{1,9}\u017f??b",
    r"[\s\S]{5,40}\u03b9{50}[a-z]",
    r"(?:saldo\s+)?total",
    "(a|a)" * 9 + "X",
    "a{0,200}" + chr(0x17F) + "{1,9}",
    r"[^b]{1,9}\s{2}[^b]*?İ",
    r".+X{0,3}\W?" + chr(0x17F),
    r"\w*\s[à-ÿ]*é{2}",
    r".*(total|summa|saldo).*",
    r"\s*(saldo|balance)\s*$",
]
"""The slowest patterns that fuzzing found and that stay within the budget. A child process times them together."""
MAX_SEARCH_SECONDS = 0.25
"""About 0.008 s on an idle M1."""
_TIMER = """
import re, sys, time
worst = 0.0
for p in sys.argv[1:]:
    c = re.compile(p, re.I)
    for text in ("a" * 200, "a" * 199 + "!", " " * 200, "Aa" * 100, "a " * 100, "\\u03b9" * 200, "\\u0663" * 200,
                 "\\u00e9" * 200, "\\u017f\\u0130\\u00df\\u212a" * 50, "a\\u0663" * 100, "saldo " * 33,
                 "balance " * 25, "total" + " " * 195, "saldo" + "1" * 195, "1," * 100, "a" * 198 + "\\n\\n"):
        best = 9.0
        for _ in range(3):  # best of three: a busy worker must not fail the test
            t = time.perf_counter(); c.search(text); best = min(best, time.perf_counter() - t)
        worst = max(worst, best)
print(worst)
"""


def _slowest_search(patterns: list[str]) -> float:
    """Seconds of the slowest search, in a child: an exploding pattern hits the hard timeout, not this process."""
    cmd = [sys.executable, "-W", "ignore", "-c", _TIMER, *patterns]
    run = subprocess.run(cmd, capture_output=True, text=True, timeout=30, check=True)  # noqa: S603  # fixed argv
    return float(run.stdout)


def _recipe(*patterns: str) -> Recipe:
    return Recipe(
        id="any-csv-test",
        fingerprint=fingerprint_for("csv", HEADER),
        columns=[
            RecipeColumn(source="Datum", field="booking_date"),
            RecipeColumn(source="Text", field="description"),
            RecipeColumn(source="Belopp", field="amount"),
        ],
        skip_patterns=list(patterns),
    )


@pytest.mark.req("REQ-25")
@pytest.mark.parametrize("pattern", ATTACKS)
def test_recipe_refuses_a_pattern_that_can_backtrack_without_bound(pattern):
    with pytest.raises(ValidationError, match="skip pattern"):
        _recipe(pattern)


@pytest.mark.req("REQ-25")
@pytest.mark.parametrize("pattern", LEGITIMATE)
def test_recipe_accepts_an_ordinary_pattern(pattern):
    assert _recipe(pattern).skip_patterns == [pattern]


@pytest.mark.req("REQ-25")
@pytest.mark.parametrize("pattern", [r"\u0345*[\u03b9]*\w*X", r"\d*\d*\d*X", r"[^x]*[a-z]*\w*X", r"(\s*)(\s*)\s*X"])
def test_runs_that_share_characters_stay_multiplied(pattern):
    with pytest.raises(UnsafePatternError, match="too many ways"):
        check_pattern(pattern)


@pytest.mark.req("REQ-25")
def test_an_unknown_parser_tree_is_refused(monkeypatch):
    class Parser:
        @staticmethod
        def parse(pattern, flags):
            return [("NEW_SHAPE",)]

    monkeypatch.setattr("domain.safe_pattern.import_module", lambda name: Parser)
    with pytest.raises(UnsafePatternError, match="cannot analyse"):
        check_pattern("summa")


@pytest.mark.req("REQ-25")
def test_slowest_accepted_patterns_run_fast():
    for p in SLOWEST_ACCEPTED:
        check_pattern(p)
    assert _slowest_search(SLOWEST_ACCEPTED) < MAX_SEARCH_SECONDS


_ATOMS = ["a", ".", r"\w", r"\s", r"\W", "[ab]", "[^b]", r"\d", r"\u017f", "$", "^", r"\b", "", "X"]
_UNICODE_ATOMS = [
    "٣",
    "é",
    "ß",
    "İ",
    chr(0x212A),
    "[à-ÿ]",
    f"[{chr(0x660)}-{chr(0x669)}]",
    r"\D",
    r"\S",
    r"\u0345",
    r"\u03b9",
    "i",
    "s",
]
_GROUPS = ["(", "(?:", "(?i:", "(?s:", "(?a:", "(?u:", "(?-i:"]
_QUANTIFIERS = ["", "", "", "*", "+", "?", "*?", "{0,3}", "{2}", "{1,9}", "{0,200}", "{50}", "{3,}"]


def _random_pattern(rng: random.Random, atoms: list[str], groups: list[str], depth: int = 0) -> str:
    out = ""
    for _ in range(rng.randint(1, 5)):
        if depth < 3 and rng.random() < 0.25:
            options = [_random_pattern(rng, atoms, groups, depth + 1) for _ in range(rng.choice([1, 2, 3]))]
            atom = rng.choice(groups) + "|".join(options) + ")"
        else:
            atom = rng.choice(atoms)
        out += atom + rng.choice(_QUANTIFIERS)
    return out


@pytest.mark.req("REQ-25")
@pytest.mark.parametrize(
    ("atoms", "groups"), [(_ATOMS, ["("]), (_ATOMS + _UNICODE_ATOMS, _GROUPS)], ids=["ascii", "unicode-and-flags"]
)
def test_random_accepted_patterns_run_fast(atoms, groups):
    """Deterministic seed, so a failure repeats.

    Odd but valid syntax warns.
    """
    rng, accepted = random.Random(7), []  # noqa: S311  # test data, not security
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        while len(accepted) < 400:
            p = _random_pattern(rng, atoms, groups)
            try:
                check_pattern(p)
            except (UnsafePatternError, re.error):
                continue
            accepted.append(p)
    assert _slowest_search(accepted) < MAX_SEARCH_SECONDS


@pytest.mark.req("REQ-25")
def test_matching_reads_only_the_capped_text():
    rows = [["2024-01-01", "x" * MAX_MATCH_CHARS + " summa", "1,00"], ["2024-01-02", "summa", "2,00"]]
    run = apply_recipe([SourceTable(page=1, index=1, header=HEADER, rows=rows)], _recipe("summa"))
    assert run is not None
    assert run.skipped_by_pattern == 1


@pytest.mark.req("REQ-22")
def test_the_caller_can_stop_a_long_run_between_rows():
    """No clock in the domain: the pattern loop asks its caller before every row."""

    class Stopped(Exception):
        pass

    asked = []

    def check() -> None:
        asked.append(None)
        if len(asked) == 3:
            raise Stopped

    table = SourceTable(page=1, index=1, header=HEADER, rows=[["2024-01-01", "x", "1,00"]] * 50)
    with pytest.raises(Stopped):
        apply_recipe([table], _recipe("summa"), check=check)
    assert len(asked) == 3


@pytest.mark.req("REQ-22")
def test_a_job_time_limit_ends_the_pattern_loop():
    """One second per look at the clock. Stopped inside the loop, not after the 500 rows."""
    ticks = itertools.count()
    recipes = MemoryRecipeStore()
    recipes.save(_recipe("summa"), None)
    service = ParseStatementService(
        reader=FileReader(),
        store=MemoryArtifactStore(),
        banks=TomlBankRegistry(),
        recipes=recipes,
        monotonic=lambda: float(next(ticks)),
    )
    data = "Datum;Text;Belopp\n" + "2024-01-01;kaffe;-1,00\n" * 500
    request = ParseRequest(data=data.encode(), filename="st.csv", options=ParseOptions(timeout_s=100))
    assert service.parse(request).metadata.error_code == "timeout"
    assert next(ticks) < 150
