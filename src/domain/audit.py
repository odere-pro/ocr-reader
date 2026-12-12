from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

ModelName = Annotated[str, StringConstraints(pattern=r"^[\w.:/@+-]{1,120}$")]
OutcomeCode = Annotated[str, StringConstraints(pattern=r"^[a-z_]{1,40}$")]


ModelRole = Literal["vision", "identify_bank", "draft_recipe"]


class AuditEvent(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        json_schema_extra={
            "description": (
                "One model call: the role, the model, the page, the tokens, the wall time and how the call ended."
            )
        },
    )

    role: ModelRole
    model: ModelName
    page: int | None = Field(default=None, ge=1)
    tokens_in: int | None = Field(default=None, ge=0)
    tokens_out: int | None = Field(default=None, ge=0)
    seconds: float = Field(ge=0)
    outcome: OutcomeCode
