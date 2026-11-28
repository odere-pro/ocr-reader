"""A file with several accounts: its recipe run on each account alone."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from application.account_quality import merge_quality
from application.attempt import AccountRun, Attempt
from application.validate import apply_quality
from domain.account_split import AccountGroup, account_groups, repeated_accounts
from domain.banks import header_text
from domain.date_checks import statement_period
from domain.document import DocPage
from domain.recipe import RecipeRun, apply_recipe
from domain.report import Gate, NormalisationInfo, Quality

GateFn = Callable[[RecipeRun, list[DocPage]], list[Gate]]


def _run(group: AccountGroup, attempt: Attempt, context: dict[str, Any]) -> RecipeRun | None:
    """The file's own currency goes before a recipe's: it is printed for this account."""
    account, recipe = group.account, attempt.recipe
    if account.currency:
        recipe = recipe.model_copy(update={"default_currency": None})
    own = {
        "account": group.id_keys,
        "default_currency": account.currency or context.get("default_currency"),
        "period": statement_period(header_text(group.pages[0].text)),
    }
    return apply_recipe([t for p in group.pages for t in p.tables], recipe, **(context | own))


def account_runs(pages: Sequence[DocPage], attempt: Attempt, context: dict[str, Any], gate: GateFn) -> list[AccountRun]:
    """One run per account, each with its own account, currency and pages; empty when the file is not split."""
    out: list[AccountRun] = []
    for group in account_groups(pages):
        run = _run(group, attempt, context)
        if run is None:
            return []
        out.append(AccountRun(group, run, gate(run, group.pages)))
    for i, failed in repeated_accounts([a.run.applied.rows for a in out]).items():
        out[i].gates = [g for g in out[i].gates if g.name != failed.name] + [failed]
    return out


def file_quality(q: Quality, attempt: Attempt) -> Quality:
    """Fill ``q`` from a file's run, or from the runs of its accounts."""
    if not attempt.accounts:
        return apply_quality(q, attempt.run, attempt.gates)
    return merge_quality(q, [apply_quality(Quality(), a.run, a.gates) for a in attempt.accounts])


def file_info(attempt: Attempt) -> NormalisationInfo:
    """How the rows were normalised; the source order only when every account has the same."""
    infos = [r.normalised.info for r in attempt.runs]
    orders = {i.source_order for i in infos}
    return infos[0] if len(orders) == 1 else infos[0].model_copy(update={"source_order": "unknown"})
