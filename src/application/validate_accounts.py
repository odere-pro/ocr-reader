"""Standard CSV rows of several accounts, for ``ValidateStatement``: each account's rows are checked alone."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

from domain.account_split import MAX_ACCOUNTS
from domain.document import SourceTable
from domain.export import standard_csv
from domain.report import AccountInfo, AccountStatement, StatementReport, Transaction

_STANDARD = {"transaction_id", "booking_date", "account", "currency"}
"""A bank's own Account column may name the other party."""


def account_tables(tables: list[SourceTable]) -> list[list[SourceTable]]:
    """The tables of each (account, currency) of a standard CSV; one group of all when it names one, too many, or
    leaves a row without an account."""
    if len(tables) != 1 or not set(tables[0].header) >= _STANDARD:
        return [tables]
    [table] = tables
    places = [table.header.index(c) for c in ("account", "currency")]
    groups: dict[tuple[str, ...], list[int]] = {}
    for i, row in enumerate(table.rows):
        groups.setdefault(tuple(row[p].strip() if p < len(row) else "" for p in places), []).append(i)
    if any(not account for account, _ in groups) or not 1 < len(groups) <= MAX_ACCOUNTS:
        return [tables]
    return [
        [replace(table, rows=[table.rows[i] for i in rows], row_numbers=[table.row_number(i) for i in rows])]
        for rows in groups.values()
    ]


def transactions_csv(transactions: Sequence[Transaction]) -> str:
    """Standard CSV of rows without their report. With several account indexes, a placeholder names each account."""
    places = {index: i for i, index in enumerate(sorted({t.account_index for t in transactions}))}
    accounts = [AccountStatement(account=AccountInfo(number=f"account {i + 1}")) for i in places.values()]
    rows = [t.model_copy(update={"account_index": places[t.account_index]}) for t in transactions]
    return standard_csv(StatementReport(transactions=rows, accounts=accounts if len(accounts) > 1 else []))
