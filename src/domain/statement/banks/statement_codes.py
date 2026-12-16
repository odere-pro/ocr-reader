from __future__ import annotations

from collections.abc import Sequence

from domain.statement.banks.account_split import own_iban
from domain.statement.banks.banks import StatementCodes
from domain.tables.document import DocPage


def statement_codes(pages: Sequence[DocPage]) -> list[StatementCodes]:
    return [StatementCodes(own_iban(p), p.bic, p.issuer) for p in pages if p.tables or p.account]
