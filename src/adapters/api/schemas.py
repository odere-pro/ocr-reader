from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from domain.kernel.report import ProcessMetadata, StatementReport, Transaction


class ParseResponse(BaseModel):
    job_id: str
    run_id: str
    status: Literal["ok", "needs_review", "failed"]
    report: StatementReport
    metadata: ProcessMetadata
    csv: str = Field(description="Standard-schema CSV text.")


class ValidateBody(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "description": (
                "Exactly one of ``csv`` (text) or ``transactions`` (standard transaction objects, as the API "
                "returns them)."
            )
        },
    )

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
