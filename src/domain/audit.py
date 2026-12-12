"""The audit record of one model call. It holds names, numbers and codes only, so it can never carry document text."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

ModelName = Annotated[str, StringConstraints(pattern=r"^[\w.:/@+-]{1,120}$")]
"""A model tag such as ``qwen3.5:latest``. Spaces and free text do not match."""
OutcomeCode = Annotated[str, StringConstraints(pattern=r"^[a-z_]{1,40}$")]
"""``ok`` or a stable error code from ``domain.errors``."""


ModelRole = Literal["vision", "identify_bank", "draft_recipe"]
"""What the model is asked to do. Each model call has one role."""


class AuditEvent(BaseModel):
    """One model call: the role, the model, the page, the tokens, the wall time and how the call ended."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    role: ModelRole
    model: ModelName
    page: int | None = Field(default=None, ge=1)
    tokens_in: int | None = Field(default=None, ge=0)
    """None when the server gives no count."""
    tokens_out: int | None = Field(default=None, ge=0)
    seconds: float = Field(ge=0)
    """Wall time in seconds, including the wait for a free model."""
    outcome: OutcomeCode
