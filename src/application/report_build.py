"""The ``StatementReport`` of one finished recipe run. Pure: the pipeline supplies every part."""

from __future__ import annotations

from typing import Any

from application.attempt import AccountRun, Attempt
from domain.document import DocPage
from domain.recipe import RecipeRun
from domain.report import AccountInfo, AccountStatement, StatementReport, Transaction


def _statement(run: RecipeRun, pages: list[DocPage], account: AccountInfo) -> AccountStatement:
    n = run.normalised
    return AccountStatement(
        account=account.model_copy(update={"currency": account.currency or n.currency}),
        currency=n.currency,
        period_start=n.transactions[0].booking_date if n.transactions else None,
        period_end=n.transactions[-1].booking_date if n.transactions else None,
        opening_balance=n.opening_balance,
        closing_balance=n.closing_balance,
        pending_rows=len(n.pending) + sum(p.pending for p in pages),
        rows=len(n.transactions),
    )


def _rows(accounts: list[AccountRun]) -> list[Transaction]:
    return [
        t.model_copy(update={"account_index": i}) for i, a in enumerate(accounts) for t in a.run.normalised.transactions
    ]


def _summary(accounts: list[AccountStatement]) -> dict[str, Any]:
    """The report's own fields: those of its one account, or what several have in common."""
    if len(accounts) == 1:
        return accounts[0].model_dump(exclude={"rows", "account"}) | {"account": accounts[0].account}
    currencies = {a.currency for a in accounts}
    return {
        "currency": currencies.pop() if len(currencies) == 1 else None,
        "period_start": min((a.period_start for a in accounts if a.period_start), default=None),
        "period_end": max((a.period_end for a in accounts if a.period_end), default=None),
        "pending_rows": sum(a.pending_rows for a in accounts),
    }


def build_report(attempt: Attempt, pages: list[DocPage], *, account: AccountInfo, **facts: Any) -> StatementReport:
    """``account`` is what the file's header says; of several accounts each brings its own. ``facts``: ``bank``,
    ``file_type``, ``layout_id``."""
    run = attempt.run
    if attempt.accounts:
        accounts = [_statement(a.run, a.group.pages, a.group.account) for a in attempt.accounts]
        transactions = _rows(attempt.accounts)
    else:
        accounts, transactions = [_statement(run, pages, account)], run.normalised.transactions
    return StatementReport(
        **facts,
        **_summary(accounts),
        accounts=accounts,
        source_columns=run.mapping.header,
        transactions=transactions,
    )
