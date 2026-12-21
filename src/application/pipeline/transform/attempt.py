from __future__ import annotations

from dataclasses import dataclass, field

from application.pipeline.extract.stage_extract import UNCLEAR
from domain.checks.gates import READING_GATES, failures
from domain.kernel.report import Gate
from domain.statement.banks import AccountGroup
from domain.statement.recipe import Recipe, RecipeRun

UNCLEAR_FIELDS = ("booking_date", "value_date", "amount", "debit", "credit", "balance")


def flag_unclear(run: RecipeRun) -> None:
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
    accounts: list[AccountRun] = field(default_factory=list)

    @property
    def failed(self) -> list[str]:
        return failures(self.gates)

    @property
    def recipe_failed(self) -> list[str]:
        return failures([g for g in self.gates if g.name not in READING_GATES])

    @property
    def runs(self) -> list[RecipeRun]:
        return [a.run for a in self.accounts] or [self.run]
