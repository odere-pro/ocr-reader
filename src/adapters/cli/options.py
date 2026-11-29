"""Options and config loading shared by the CLI command modules."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

import typer
from rich.console import Console
from rich.markup import escape

from domain.errors import OcrReaderError

console = Console()
err_console = Console(stderr=True)  # spinner and notes: stdout stays clean for pipes

ConfigOpt = Annotated[Path | None, typer.Option("--config", "-c", help="ReaderConfig TOML (ocr-reader.toml.example).")]
OutOpt = Annotated[Path, typer.Option("--out", "-o", help="Job folders, runs DB and logs go here.")]
M1Opt = Annotated[bool, typer.Option("--m1-32gb", help="Defaults for a MacBook Pro M1 32 GB.")]


def read_truth(path: Path | None) -> str | None:
    """Ground-truth CSV text for ``ParseOptions`` (the core never reads files itself)."""
    return path.read_text(encoding="utf-8-sig") if path is not None and path.exists() else None


def load_config(config: Path | None, m1: bool = False, **overrides: Any) -> Any:
    from ocr_reader import ReaderConfig

    clean = {k: v for k, v in overrides.items() if v is not None}
    try:
        if config:
            return ReaderConfig.from_toml(config, **clean)
        return ReaderConfig.m1_32gb(**clean) if m1 else ReaderConfig(**clean)
    except Exception as exc:  # pydantic / toml errors
        console.print(f"[red]Invalid config:[/] {escape(str(exc))}")
        raise typer.Exit(exc.spec.exit_code if isinstance(exc, OcrReaderError) else 2) from exc
