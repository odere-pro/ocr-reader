"""Engine settings: the single source of the model choice and engine defaults (see docs/adr/0001)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

DEFAULT_MODEL = "qwen3.5:latest"
KeepFiles = Literal["problems", "always", "never"]


@dataclass(frozen=True)
class EngineSettings:
    model: str = DEFAULT_MODEL  # one local model: reads images and drafts recipes / decides banks
    retry_dpi: int = 300  # a page that fails its gates is re-read once at this resolution
    ocr_retries: bool = True
    max_recipe_revisions: int = 2  # a drafted recipe may be revised this many times after failing the gates
    learn_recipes: bool = True  # save recipes (with a regression sample) that pass every gate
    keep_files: KeepFiles = "problems"  # raw upload and debug files: failed and needs_review runs only
    tool_version: str = "0.0.0"
