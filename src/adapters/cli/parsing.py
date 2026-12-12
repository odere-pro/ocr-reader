"""The ``parse`` command: a table of results, or one statement as clean JSON or CSV on stdout (``--format``).

The control-character filter covers C0, C1 and DEL, except tab and newline, so file names and document text
cannot drive the terminal. A configuration error ends the whole command, because no file can work. A raw file
with a temporary name starting with a dot is half written: the command skips it.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any

import typer
from rich.markup import escape
from rich.table import Table as RichTable
from rich.text import Text

from adapters.cli import share
from adapters.cli.options import ConfigOpt, M1Opt, OutOpt, console, err_console, load_config, read_truth
from domain.errors import ConfigurationError, OcrReaderError, spec_for

if TYPE_CHECKING:
    from application.ports import ParseOptions, ParseRequest, ParseResult

cli = typer.Typer()

MAX_REASONS = 30
REASONS_PER_FILE = 5
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


class Format(StrEnum):
    table = "table"
    json = "json"
    csv = "csv"


DayFirstOpt = Annotated[
    bool, typer.Option("--day-first/--month-first", help="How to read 03/04 when nothing else decides.")
]
CurrencyOpt = Annotated[str | None, typer.Option("--currency", help="Currency for rows without one, e.g. SEK.")]
TimeoutOpt = Annotated[float | None, typer.Option("--timeout", help="Time limit per file in seconds.")]
CacheOpt = Annotated[
    bool, typer.Option("--use-cache/--no-cache", help="Return the stored result of the same file and options.")
]
FormatOpt = Annotated[Format, typer.Option("--format", help="json or csv: one file, the result alone on stdout.")]

PagesOpt = Annotated[str | None, typer.Option("--pages", "-p", help='PDF pages to read, e.g. "1-3,7".')]


def _files(path: Path) -> list[Path]:
    if not path.is_dir():
        return [path]
    return sorted(p for p in path.iterdir() if p.is_file() and not p.name.startswith(".") and ".truth." not in p.name)


def printable(text: str) -> str:
    return _CONTROL_RE.sub("", text)


def write_out(text: str) -> None:
    """Exact text into a pipe or file (``typer.echo`` would strip ANSI); control characters dropped on a terminal."""
    sys.stdout.write(printable(text) if sys.stdout.isatty() else text)


def _options(**given: Any) -> ParseOptions:
    from application.parse_options import checked_options

    try:
        return checked_options(**given)
    except OcrReaderError as exc:
        err_console.print(Text(str(exc)))
        raise typer.Exit(exc.spec.exit_code) from exc


def _reasons(name: str, r: ParseResult) -> list[str]:
    found = [f"{name}: {x}" for x in r.metadata.quality.review_reasons[:REASONS_PER_FILE]]
    return found + ([f"{name}: {r.metadata.error}"] if r.metadata.error else [])


def _row(name: str, r: ParseResult) -> list[str]:
    m, q = r.metadata, r.metadata.quality
    return [
        escape(printable(name)),
        m.status if not m.error_code else f"{m.status} ({m.error_code})",
        escape(printable(m.bank.name or "?")),
        str(q.rows),
        m.recipe.method + (" +saved" if m.recipe.saved else ""),
        str(m.models.calls),
        "yes" if q.straight_through else "no",
        "-" if q.accuracy is None else f"{q.accuracy:.1%}",
        f"{m.timings.total_s:.1f}",
        r.job_id,
    ]


@dataclass(frozen=True)
class _Outcome:
    """What is kept of a parsed file until the folder ends: never its report or CSV."""

    row: list[str]
    reasons: list[str]
    status: str
    error_code: str | None


def _outcome(name: str, r: ParseResult) -> _Outcome:
    return _Outcome(_row(name, r), _reasons(name, r), r.metadata.status, r.metadata.error_code)


def _doing(name: str, stage: str = "", done: float = 0.0) -> Text:
    """The spinner's text: the file, its stage and, once part of the stage is done, how much."""
    return Text(f"{printable(name)}: {stage}{f' {done:.0%}' if done else ''} …" if stage else f"{printable(name)} …")


def _parse_one(service: Any, request: ParseRequest, name: str, fmt: Format, share_run: bool) -> _Outcome:
    with err_console.status(_doing(name)) as status:
        try:
            r = service.parse(request, progress=lambda stage, done: status.update(_doing(name, stage, done)))
        except ConfigurationError as exc:
            err_console.print(Text(printable(str(exc))))
            raise typer.Exit(exc.spec.exit_code) from exc
    if fmt is not Format.table:
        _print_one(name, r, fmt)
    if share_run:
        share.share(r.metadata.model_dump(mode="json"))
    return _outcome(name, r)


def _print_table(outcomes: list[_Outcome], out_dir: Path) -> None:
    table = RichTable("file", "status", "bank", "rows", "method", "calls", "STP", "accuracy", "s", "job")
    for o in outcomes:
        table.add_row(*o.row)
    console.print(table)
    for line in [x for o in outcomes for x in o.reasons][:MAX_REASONS]:
        console.print(f"  [yellow]{escape(printable(line))}[/]")
    console.print(f"[dim]outputs: {out_dir}/<job>/ · dashboard: ocr-reader dash --db {out_dir}/ocr-reader.db[/]")


def _print_one(name: str, r: ParseResult, fmt: Format) -> None:
    """The report or CSV alone on stdout (nothing for a failed run); the reasons go to stderr."""
    for line in _reasons(name, r):
        err_console.print(Text(printable(line)))
    if r.metadata.status != "failed":
        write_out(r.report.model_dump_json(indent=2) + "\n" if fmt is Format.json else r.csv)


def _exit_code(outcomes: list[_Outcome]) -> int:
    failed = [o.error_code for o in outcomes if o.status == "failed"]
    if failed and len(outcomes) == 1:
        return spec_for(failed[0]).exit_code
    if failed:
        return 1
    return 2 if any(o.status == "needs_review" for o in outcomes) else 0


@cli.command()
def parse(
    input: Annotated[Path, typer.Argument(exists=True, help="Statement file, or a folder of them.")],
    out: OutOpt = Path("out"),
    config: ConfigOpt = None,
    model: Annotated[str | None, typer.Option(help="Local model for images and text (default qwen3.5:latest).")] = None,
    expected: Annotated[Path | None, typer.Option(help="Ground-truth CSV (standard schema) → accuracy.")] = None,
    expected_suffix: Annotated[
        str | None, typer.Option(help="For folders: ground truth next to each file, e.g. '.truth.csv'.")
    ] = None,
    dialect: Annotated[list[str] | None, typer.Option(help="Extra CSV layout, e.g. handelsbanken.")] = None,
    wide: Annotated[bool, typer.Option(help="Also write parsed_wide.csv.")] = False,
    pages: PagesOpt = None,
    agents: Annotated[bool, typer.Option("--agents/--no-agents", help="Allow the model to draft recipes.")] = True,
    learn: Annotated[bool, typer.Option("--learn/--no-learn", help="Save recipes that pass every gate.")] = True,
    force_ocr: Annotated[bool, typer.Option(help="Read digital PDF pages with the model too.")] = False,
    day_first: DayFirstOpt = True,
    currency: CurrencyOpt = None,
    timeout: TimeoutOpt = None,
    use_cache: CacheOpt = False,
    format: FormatOpt = Format.table,
    share_run: share.ShareOpt = False,
    m1: M1Opt = False,
) -> None:
    """Parse statements (the call the budget app makes). Exit 0 = all verified, 2 = some need review, 1 = failed.
    A single failed file exits with its ERROR_SPECS exit code."""
    from ocr_reader import ParseRequest, build_service

    if format is not Format.table and input.is_dir():
        raise typer.BadParameter("json and csv take one file, not a folder", param_hint="--format")
    options = _options(
        dialects=dialect or [], wide=wide, pages=pages, use_agents=agents, learn_recipes=learn, force_ocr=force_ocr,
        day_first=day_first, default_currency=currency, timeout_s=timeout, use_cache=use_cache,
    )  # fmt: skip
    cfg = load_config(config, m1, out_dir=out, offline_guard=True, model=model)
    outcomes: list[_Outcome] = []
    with build_service(cfg) as service:
        for f in _files(input):
            truth = expected or (f.with_name(f.name + expected_suffix) if expected_suffix else None)
            request = ParseRequest(
                path=f, interface="cli", options=options.model_copy(update={"expected_csv_text": read_truth(truth)})
            )
            outcomes.append(_parse_one(service, request, f.name, format, share_run))
    if format is Format.table:
        _print_table(outcomes, cfg.out_dir)
    raise typer.Exit(_exit_code(outcomes))
