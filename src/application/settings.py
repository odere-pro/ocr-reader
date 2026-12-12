"""Engine settings: the single source of the model choice and engine defaults (see docs/adr/0001)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

DEFAULT_MODEL = "qwen3.5:latest"
KeepFiles = Literal["problems", "always", "never"]


@dataclass(frozen=True)
class EngineSettings:
    model: str = DEFAULT_MODEL
    """One local model reads images, drafts recipes and decides banks."""
    retry_dpi: int = 300
    """A page that fails its gates is read again once at this resolution."""
    ocr_retries: bool = True
    max_recipe_revisions: int = 2
    """A drafted recipe may be revised this many times after it fails the gates."""
    learn_recipes: bool = True
    """Save recipes, with a regression sample, that pass every gate."""
    keep_files: KeepFiles = "problems"
    """Raw upload and debug files stay for failed and needs_review runs only."""
    tool_version: str = "0.0.0"
