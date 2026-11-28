"""The bank codes the statements of a bank file print for their own account. Pure."""

from __future__ import annotations

from collections.abc import Sequence

from domain.account_split import own_iban
from domain.banks import StatementCodes
from domain.document import DocPage


def statement_codes(pages: Sequence[DocPage]) -> list[StatementCodes]:
    """One entry per statement, also for one without codes: it points at no bank."""
    return [StatementCodes(own_iban(p), p.bic, p.issuer) for p in pages if p.tables or p.account]
