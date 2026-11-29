"""Request and response bodies of the HTTP API. Nothing here carries a filesystem path: files go in as uploads, and
results come out as data (the store's ``artifacts`` locations never leave the process)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from domain.report import ProcessMetadata, StatementReport, Transaction


class ParseResponse(BaseModel):
    job_id: str
    run_id: str
    status: Literal["ok", "needs_review", "failed"]
    report: StatementReport
    metadata: ProcessMetadata
    csv: str = Field(description="Standard-schema CSV text.")


class ValidateBody(BaseModel):
    """Exactly one of ``csv`` (text) or ``transactions`` (standard transaction objects, as the API returns them)."""

    model_config = ConfigDict(extra="forbid")

    csv: str | None = Field(default=None, description="Standard-schema or bank-header CSV text.")
    transactions: list[Transaction] | None = Field(
        default=None, min_length=1, description="Standard transaction objects."
    )
    default_currency: str | None = None

    @model_validator(mode="after")
    def one_source(self) -> ValidateBody:
        if (self.csv is None) == (self.transactions is None):
            raise ValueError('give exactly one of "csv" or "transactions"')
        return self
