from __future__ import annotations

from collections.abc import Sequence
from contextlib import AbstractContextManager
from typing import Any

from application.model_calls.untrusted import MAX_CELL_CHARS, fence_text, mask_numbers
from application.pipeline import parse_options
from application.ports import ParseOptions
from application.runs import job_scope, public_view
from application.validate import validate_accounts
from domain.kernel.report import Transaction


class SurfaceViews:
    def public_error(self, code: str | None, message: str | None) -> str:
        return public_view.public_error(code, message)

    def public_metadata(self, meta: Any) -> Any:
        return public_view.public_metadata(meta)

    def transactions_csv(self, transactions: Sequence[Transaction]) -> str:
        return validate_accounts.transactions_csv(transactions)

    def checked_currency(self, currency: str | None) -> str | None:
        return parse_options.checked_currency(currency)

    def checked_options(self, **given: Any) -> ParseOptions:
        return parse_options.checked_options(**given)

    def untrusted_label(self, text: str) -> str:
        return mask_numbers(fence_text(text, "untrusted_label"))[:MAX_CELL_CHARS]

    def default_limit(self, seconds: float) -> AbstractContextManager[None]:
        return job_scope.default_limit(seconds)
