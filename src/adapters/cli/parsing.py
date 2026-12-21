from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any

import typer
from rich.markup import escape
from rich.progress import Progress, SpinnerColumn, TextColumn, TimeElapsedColumn
from rich.table import Table as RichTable
from rich.text import Text

from adapters.cli import share
from adapters.cli.exits import exit_code_for
from adapters.cli.options import ConfigOpt, M1Opt, OutOpt, console, err_console, load_config, read_truth
from adapters.cli.wording import error_text, method_text, reason_text, stage_text, status_text
from domain.kernel.errors import ConfigurationError, OcrReaderError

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
    sys.stdout.write(printable(text) if sys.stdout.isatty() else text)


def _options(**given: Any) -> ParseOptions:
    from wiring import build_views

    try:
        return build_views().checked_options(**given)
    except OcrReaderError as exc:
        err_console.print(Text(str(exc)))
        raise typer.Exit(exit_code_for(exc.code)) from exc


def _reasons(name: str, r: ParseResult) -> list[str]:
    found = [f"{name}: {reason_text(x)}" for x in r.metadata.quality.review_reasons[:REASONS_PER_FILE]]
    return found + ([f"{name}: {r.metadata.error}"] if r.metadata.error else [])


def _result(r: ParseResult) -> str:
    m = r.metadata
    return status_text(m.status) if not m.error_code else f"{status_text(m.status)} ({m.error_code})"


def _row(name: str, r: ParseResult) -> dict[str, str]:
    m, q = r.metadata, r.metadata.quality
    return {
        "file": escape(printable(name)),
        "result": _result(r),
        "rows": str(q.rows),
        "bank": escape(printable(m.bank.name or "-")),
        "read by": "-"
        if m.status == "failed"
        else method_text(m.recipe.method) + (" +saved" if m.recipe.saved else ""),
        "model calls": str(m.models.calls),
        "accuracy": "-" if q.accuracy is None else f"{q.accuracy:.1%}",
        "time s": f"{m.timings.total_s:.1f}",
    }


@dataclass(frozen=True)
class _Outcome:
    row: dict[str, str]
    reasons: list[str]
    status: str
    error_code: str | None
    job_id: str = ""


def _outcome(name: str, r: ParseResult) -> _Outcome:
    return _Outcome(_row(name, r), _reasons(name, r), r.metadata.status, r.metadata.error_code, r.job_id)


def _doing(name: str, stage: str = "", done: float = 0.0, step: str = "") -> Text:
    head = f"{step} {printable(name)}" if step else printable(name)
    words = f"{stage_text(stage)}{f' {done:.0%}' if done else ''}" if stage else "starting"
    return Text(f"{head} · {words} …")


MARKS = {"ok": "[green]✓[/]", "needs_review": "[yellow]![/]", "failed": "[red]✗[/]"}


def _finished(step: str, name: str, r: ParseResult) -> str:
    m, q = r.metadata, r.metadata.quality
    head = f"{MARKS.get(m.status, '?')} {step} {escape(printable(name))}  {status_text(m.status)}"
    if m.status == "failed":
        return f"{head}: {escape(error_text(m.error_code))} [dim]\\[{m.error_code}][/]"
    reasons = len(q.review_reasons)
    tail = f" · {reasons} reason(s), listed below" if reasons else ""
    bank = escape(printable(m.bank.name or "unknown bank"))
    return f"{head} · {q.rows} rows · {bank} · {m.timings.total_s:.1f} s{tail}"


def _parse_one(service: Any, request: ParseRequest, name: str, fmt: Format, share_run: bool, step: str) -> _Outcome:
    live = fmt is Format.table
    columns = (SpinnerColumn(), TextColumn("{task.description}"), TimeElapsedColumn())
    with Progress(*columns, console=err_console, transient=True, disable=not err_console.is_terminal) as bar:
        task = bar.add_task(str(_doing(name, step=step)), total=None)
        try:
            r = service.parse(
                request,
                progress=lambda stage, done: bar.update(task, description=str(_doing(name, stage, done, step))),
            )
        except ConfigurationError as exc:
            err_console.print(Text(printable(str(exc))))
            raise typer.Exit(exit_code_for(exc.code)) from exc
    if live:
        err_console.print(_finished(step, name, r), highlight=False)
    else:
        _print_one(name, r, fmt)
    if share_run:
        share.share(r.metadata.model_dump(mode="json"))
    return _outcome(name, r)


OPTIONAL = {"model calls": "0", "accuracy": "-"}


def _summary(outcomes: list[_Outcome]) -> str:
    counts = [(sum(o.status == s for o in outcomes), status_text(s)) for s in ("ok", "needs_review", "failed")]
    parts = ", ".join(f"{n} {word}" for n, word in counts if n)
    return f"{len(outcomes)} file(s): {parts}" if outcomes else "0 files: nothing to parse"


def _print_table(outcomes: list[_Outcome], out_dir: Path) -> None:
    headers = [h for h in (outcomes[0].row if outcomes else {}) if any(o.row[h] != OPTIONAL.get(h) for o in outcomes)]
    table = RichTable(*headers)
    for o in outcomes:
        table.add_row(*(o.row[h] for h in headers))
    console.print(table)
    for line in [x for o in outcomes for x in o.reasons][:MAX_REASONS]:
        console.print(f"  [yellow]{escape(printable(line))}[/]")
    console.print(f"[bold]{_summary(outcomes)}[/]")
    for o in outcomes:
        if o.status != "failed" and o.job_id:
            line = f"outputs: {o.row['file']} → {out_dir}/{o.job_id}/ (parsed.csv, report.json)"
            console.print(line, highlight=False, soft_wrap=True)
    console.print(f"[dim]{escape(next_line(out_dir))}[/]", soft_wrap=True, highlight=False)


def next_line(out_dir: Path) -> str:
    db = "" if out_dir == Path("out") else f" DB={out_dir}/ocr-reader.db"
    return f"next: open parsed.csv; see every run with: make app dash{db}"


def _print_one(name: str, r: ParseResult, fmt: Format) -> None:
    for line in _reasons(name, r):
        err_console.print(Text(printable(line)))
    if r.metadata.status != "failed":
        write_out(r.report.model_dump_json(indent=2) + "\n" if fmt is Format.json else r.csv)


def _exit_code(outcomes: list[_Outcome]) -> int:
    failed = [o.error_code for o in outcomes if o.status == "failed"]
    if failed and len(outcomes) == 1:
        return exit_code_for(failed[0])
    if failed:
        return 1
    return 2 if any(o.status == "needs_review" for o in outcomes) else 0


@cli.command(
    help=(
        "Parse statements (the call the budget app makes). Exit 0 = all verified, 2 = some need "
        "review, 1 = failed.\n"
        "A single failed file exits with the EXIT_CODES value of its error code."
    )
)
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
    from ocr_reader import ParseRequest, build_service

    if format is not Format.table and input.is_dir():
        raise typer.BadParameter("json and csv take one file, not a folder", param_hint="--format")
    options = _options(
        dialects=dialect or [], wide=wide, pages=pages, use_agents=agents, learn_recipes=learn, force_ocr=force_ocr,
        day_first=day_first, default_currency=currency, timeout_s=timeout, use_cache=use_cache,
    )  # fmt: skip
    cfg = load_config(config, m1, out_dir=out, offline_guard=True, model=model)
    outcomes: list[_Outcome] = []
    files = _files(input)
    if format is Format.table:
        err_console.print(
            Text(f"Parsing {len(files)} file(s) from {printable(str(input))} → {cfg.out_dir}/"), soft_wrap=True
        )
    with build_service(cfg) as service:
        for i, f in enumerate(files, 1):
            truth = expected or (f.with_name(f.name + expected_suffix) if expected_suffix else None)
            request = ParseRequest(
                path=f, interface="cli", options=options.model_copy(update={"expected_csv_text": read_truth(truth)})
            )
            outcomes.append(_parse_one(service, request, f.name, format, share_run, f"[{i}/{len(files)}]"))
    if format is Format.table:
        _print_table(outcomes, cfg.out_dir)
    raise typer.Exit(_exit_code(outcomes))
