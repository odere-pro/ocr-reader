"""One recipe run of a file and its gates. A file with several accounts has one per account in ``accounts``."""

from __future__ import annotations

from dataclasses import dataclass, field

from application.stage_extract import UNCLEAR
from domain.account_split import AccountGroup
from domain.gates import READING_GATES, failures
from domain.recipe import Recipe, RecipeRun
from domain.report import Gate

# Fields where an [UNCLEAR] cell (the model could not read it) must fail the parse instead of being guessed/skipped.
UNCLEAR_FIELDS = ("booking_date", "value_date", "amount", "debit", "credit", "balance")


def flag_unclear(run: RecipeRun) -> None:
    """A cell the model marked [UNCLEAR] in a date or money column is a parse error (never a skipped line)."""
    n = run.normalised
    rows_in_error = {e.split(":", 1)[0] for e in n.parse_errors}
    for r in run.applied.rows:
        where = f"page {r.page} row {r.row}"
        field = next((f for f in UNCLEAR_FIELDS if UNCLEAR in r.values.get(f, "")), None)
        if field is not None and where not in rows_in_error:
            n.parse_errors.append(f"{where}: {field} {r.values[field]!r} (illegible in the source)")
            rows_in_error.add(where)
            n.skipped = [x for x in n.skipped if not x.startswith(f"{where}:")]


@dataclass
class AccountRun:
    group: AccountGroup
    run: RecipeRun
    gates: list[Gate]


@dataclass
class Attempt:
    recipe: Recipe
    run: RecipeRun
    gates: list[Gate]
    accounts: list[AccountRun] = field(default_factory=list)  # empty for a file of one account

    @property
    def failed(self) -> list[str]:
        return failures(self.gates)

    @property
    def recipe_failed(self) -> list[str]:
        """Failures a better recipe could fix (not page-reading problems)."""
        return failures([g for g in self.gates if g.name not in READING_GATES])

    @property
    def runs(self) -> list[RecipeRun]:
        """The runs the report is made of."""
        return [a.run for a in self.accounts] or [self.run]
