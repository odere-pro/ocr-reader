from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

DEFAULT_MODEL = "qwen3.5:latest"
KeepFiles = Literal["problems", "always", "never"]


@dataclass(frozen=True)
class EngineSettings:
    model: str = DEFAULT_MODEL
    retry_dpi: int = 300
    ocr_retries: bool = True
    max_recipe_revisions: int = 2
    learn_recipes: bool = True
    keep_files: KeepFiles = "problems"
    tool_version: str = "0.0.0"
