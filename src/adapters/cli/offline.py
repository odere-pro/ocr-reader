from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any

import typer

from adapters.cli.exits import exit_code_for
from adapters.cli.options import ConfigOpt, M1Opt, OutOpt, load_config
from domain.kernel.errors import classify

cli = typer.Typer()

FileArg = Annotated[Path, typer.Argument(exists=True, dir_okay=False, readable=True)]


def _run(call: Callable[[Any], Any], config: Path | None, m1: bool, out: Path, review: bool = False) -> None:
    from ocr_reader import build_service

    with build_service(load_config(config, m1, out_dir=out, offline_guard=True)) as service:
        try:
            result = call(service)
            typer.echo(result.model_dump_json(indent=2))
        except Exception as exc:
            err = classify(exc)
            typer.echo(json.dumps({"error": err.to_dict()}, indent=2))
            raise typer.Exit(exit_code_for(err.code)) from exc
    if review and not result.data_verified:
        raise typer.Exit(2)


@cli.command(
    help=(
        "What a file is (type, bank, header, rows) with no model call. Exit 0 ok, else the error's code (3 bad file)."
    )
)
def inspect(file: FileArg, out: OutOpt = Path("out"), config: ConfigOpt = None, m1: M1Opt = False) -> None:
    data = file.read_bytes()
    _run(lambda s: s.inspect(data, file.name), config, m1, out)


@cli.command(
    help=(
        "Check CSV (standard or bank columns) with no model call. Exit 0 = verified, 2 = needs review, else error code."
    )
)
def validate(
    file: FileArg,
    out: OutOpt = Path("out"),
    config: ConfigOpt = None,
    currency: Annotated[str | None, typer.Option(help="Currency for rows without one, e.g. SEK.")] = None,
    m1: M1Opt = False,
) -> None:
    from wiring import build_views

    text = file.read_text(encoding="utf-8-sig")
    _run(
        lambda s: s.validate_csv(text, default_currency=build_views().checked_currency(currency)),
        config,
        m1,
        out,
        review=True,
    )
