from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from application.pipeline.transform.attempt import AccountRun, Attempt
from application.validate import apply_quality
from application.validate.account_quality import merge_quality
from domain.banks import header_text
from domain.banks.account_split import AccountGroup, account_groups, repeated_accounts
from domain.document import DocPage
from domain.recipe import RecipeRun, apply_recipe
from domain.report import Gate, NormalisationInfo, Quality
from domain.values.date_checks import statement_period

GateFn = Callable[[RecipeRun, list[DocPage]], list[Gate]]


def _run(group: AccountGroup, attempt: Attempt, context: dict[str, Any]) -> RecipeRun | None:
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
    if not attempt.accounts:
        return apply_quality(q, attempt.run, attempt.gates)
    return merge_quality(q, [apply_quality(Quality(), a.run, a.gates) for a in attempt.accounts])


def file_info(attempt: Attempt) -> NormalisationInfo:
    infos = [r.normalised.info for r in attempt.runs]
    orders = {i.source_order for i in infos}
    return infos[0] if len(orders) == 1 else infos[0].model_copy(update={"source_order": "unknown"})
