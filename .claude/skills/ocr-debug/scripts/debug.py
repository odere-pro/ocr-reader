"""Debug ocr-reader: one run, the event and server logs, jobs in progress, and ready-made questions about the logs.

Usage (``--out`` and ``--db`` go before the subcommand):
  uv run python .claude/skills/ocr-debug/scripts/debug.py [--out out] run [JOB_OR_RUN_ID]
  ... diagnose [JOB_OR_RUN_ID]          why the newest failed or needs_review run went wrong, what to read next
  ... logs [--level L] [--event E] [--run ID] [--job ID] [--trace ID] [--text T] [--since T] [--until T]
           [-n 40] [--before ID] [--json]            pages of the run database, else of <out>/events.jsonl
  ... logs --server api|mcp|dash [--previous] [-n 40]   the server log <out>/run/<server>.log, or the one before
  ... progress [--json]                 jobs in progress and stalled ones
  ... insights [NAME | --all] [--days 7] [--json]    ready-made questions; no name lists them

Read-only: never writes, never calls a model. ``diagnose`` and ``insights`` print no file name and no event text.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from pathlib import Path
from typing import Any

from adapters.telemetry.event_log import EventFilter, event_page
from adapters.telemetry.insights import BY_NAME, DEFAULT_DAYS, GROUPS, INSIGHTS, run_insight
from adapters.telemetry.progress import active_jobs
from adapters.telemetry.queries import time_limit
from adapters.telemetry.sqlite import open_read_only
from domain.errors import spec_for

SERVERS = ("api", "mcp", "dash")
DIGEST_ROWS, MAX_RUN_EVENTS, MAX_FILES, MAX_LINES = 3, 500, 12, 1000


# Control characters except tab and newline: a file name or a log line must not drive the terminal.
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def printable(text: str) -> str:
    return _CONTROL.sub("", text)


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def find_job(out: Path, ident: str | None) -> Path | None:
    metas = sorted(out.glob("*/metadata.json"), key=lambda p: p.stat().st_mtime)
    if ident is None:
        return metas[-1].parent if metas else None
    for meta in reversed(metas):
        if meta.parent.name == ident or json.loads(meta.read_text(encoding="utf-8")).get("run_id") == ident:
            return meta.parent
    return None


def failed_gates(quality: dict[str, Any]) -> str:
    gates = quality.get("gates") or []
    names = [g.get("name", "?") for g in gates if g.get("applicable", True) and not g.get("passed", True)]
    return ", ".join(names) or "none"


def summary(meta: dict[str, Any]) -> list[str]:
    inp, bank, models = meta.get("input") or {}, meta.get("bank") or {}, meta.get("models") or {}
    quality, timings, recipe = meta.get("quality") or {}, meta.get("timings") or {}, meta.get("recipe") or {}
    stages = " ".join(f"{k}={v}" for k, v in (timings.get("stages") or {}).items())
    actions = [
        a.get("action", a.get("name", "?")) if isinstance(a, dict) else str(a) for a in meta.get("agent_actions") or []
    ]
    return [
        f"job        {meta.get('job_id')}  run {meta.get('run_id')}  created {meta.get('created')}",
        f"status     {meta.get('status')}  error_code={meta.get('error_code')}  error={meta.get('error')}",
        f"input      {inp.get('filename')}  type={inp.get('file_type')}  pages={inp.get('pages')}",
        f"bank       {bank.get('name')}  method={bank.get('method')}  confidence={bank.get('confidence')}",
        f"recipe     {recipe.get('id')}  origin={recipe.get('origin')}  saved={recipe.get('saved')}",
        f"model      calls={models.get('calls')}  tokens={models.get('tokens_in')}/{models.get('tokens_out')}",
        f"quality    rows={quality.get('rows')}  verified={quality.get('data_verified')}"
        f"  failed_gates={failed_gates(quality)}",
        f"timings    total_s={timings.get('total_s')}  {stages}",
        f"actions    {', '.join(actions) or 'none'}",
    ]


def event_line(ev: dict[str, Any]) -> str:
    skip = {"ts", "event", "run_id", "trace_id", "job_id"}
    rest = " ".join(f"{k}={v}" for k, v in ev.items() if k not in skip)
    return printable(f"{ev.get('ts', '?')} {ev.get('event', '?'):<16} {rest}").replace("\n", " ")


def cmd_run(out: Path, ident: str | None) -> int:
    job = find_job(out, ident)
    if job is None:
        print(f"No job {ident or ''} under {out}/. Parse a file first: uv run ocr-reader parse FILE --out {out}")
        return 1
    meta = json.loads((job / "metadata.json").read_text(encoding="utf-8"))
    print(printable("\n".join(summary(meta))))
    files = sorted(p.relative_to(job).as_posix() for p in job.rglob("*") if p.is_file())
    print(f"files      {job}/: {', '.join(files)}")
    events = [e for e in load_jsonl(out / "events.jsonl") if e.get("run_id") == meta.get("run_id")]
    print(f"\n## events ({len(events)})")
    print("\n".join(event_line(e) for e in events) or "none recorded")
    return 0


# ------------------------------------------------------------------ the run database


def cell(value: object) -> str:
    value = round(value, 4) if isinstance(value, float) else value
    return "" if value is None else str(value).replace("|", "\\|").replace("\n", " ")


def markdown(cols: list[str], rows: list[tuple[Any, ...]]) -> str:
    lines = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    return "\n".join([*lines, *("| " + " | ".join(cell(v) for v in row) + " |" for row in rows)])


def as_event(row: sqlite3.Row) -> dict[str, Any]:
    try:
        fields = json.loads(row["fields_json"] or "{}")
    except ValueError:
        fields = {"fields": row["fields_json"]}
    ids = {k: row[k] for k in ("id", "ts", "level", "event", "run_id", "job_id")}
    return fields | ids


def print_events(events: list[dict[str, Any]], *, as_json: bool) -> None:
    for ev in events:
        print(json.dumps(ev, default=str) if as_json else event_line(ev))


def server_log(out: Path, server: str, n: int, *, previous: bool = False) -> int:
    log = out / "run" / (f"{server}.log.1" if previous else f"{server}.log")
    if previous and not log.is_file():  # not started again since: the log is still the last one
        log = log.with_suffix("")
    if not log.is_file():
        print(f"No log {log}. Start it: uv run ocr-reader servers start {server}")
        return 1
    print(printable("\n".join(log.read_text(encoding="utf-8", errors="replace").splitlines()[-n:])))
    return 0


def in_file(ev: dict[str, Any], flt: EventFilter) -> bool:
    """The same filter over a line of ``events.jsonl``, which has no level and may have no ids."""
    ids = {"run_id": flt.run, "job_id": flt.job, "trace_id": flt.trace}
    name, ts = str(ev.get("event", "")), str(ev.get("ts", ""))
    return (
        all(not want or ev.get(key) == want for key, want in ids.items())
        and (name.startswith(flt.event[:-1]) if flt.event.endswith("*") else flt.event in ("", name))
        and flt.text.lower() in json.dumps(ev, ensure_ascii=False).lower()
        and (not flt.since or ts >= flt.since)
        and (not flt.until or ts <= f"{flt.until}~")
    )


def cmd_logs(args: argparse.Namespace) -> int:
    if args.server:
        return server_log(args.out, args.server, args.n, previous=args.previous)
    flt, ignored = EventFilter.of({name: getattr(args, name) for name in EventFilter.names()})
    for note in ignored:
        print(f"Ignored {note}", file=sys.stderr)
    if not args.db.is_file():
        path = args.out / "events.jsonl"
        if args.level or args.before:
            print("--level and --before need the run database", file=sys.stderr)
            return 1
        events = [e for e in load_jsonl(path) if in_file(e, flt)][-args.n :]
        print_events(events, as_json=args.json)
        if not events:
            print(f"No events in {path} for this filter.", file=sys.stderr)
        return 0
    conn = open_read_only(args.db)
    with time_limit(conn):
        page = event_page(conn, flt, before=args.before, size=args.n)
    print_events([as_event(r) for r in reversed(page.rows)], as_json=args.json)
    if page.older:
        print(f"older events: add --before {page.rows[-1]['id']}", file=sys.stderr)
    if not page.rows:
        print("No events for this filter.", file=sys.stderr)
    return 0


def database(db: Path) -> sqlite3.Connection:
    if not db.is_file():
        raise SystemExit(f"No database at {db}. Parse a file first, or pass --db PATH.")
    return open_read_only(db)


def cmd_progress(args: argparse.Namespace) -> int:
    jobs = active_jobs(database(args.db))
    if args.json:
        print(json.dumps([j.as_dict() for j in jobs], indent=2))
        return 0
    for j in jobs:
        pages = f"{j.pages_done}/{j.pages_total} pages" if j.fraction is not None else "-"
        now = f" page {j.page} {j.reading or ''}".rstrip() if j.page else ""
        print(f"{j.state:<8} run {j.run_id}  {j.stage}{now}  {pages}  {j.elapsed_s:.0f} s, quiet {j.quiet_s:.0f} s")
    if not jobs:
        print("No job in progress.")
    return 0


def cmd_insights(args: argparse.Namespace) -> int:
    if args.name and args.name not in BY_NAME:
        print(f"No insight {args.name!r}. Known: {', '.join(BY_NAME)}")
        return 1
    if not args.name and not args.all:
        for group in GROUPS:
            print(f"## {group}")
            print("\n".join(f"{i.name:<20} {i.question}" for i in INSIGHTS if i.group == group))
        return 0
    conn, found = database(args.db), {}
    for insight in [BY_NAME[args.name]] if args.name else INSIGHTS:
        cols, rows = run_insight(conn, insight, args.days)
        found[insight.name] = [dict(zip(cols, row, strict=True)) for row in rows]
        if args.json or (args.all and not rows):
            continue
        rows = rows[:DIGEST_ROWS] if args.all else rows
        print(f"## {insight.name}: {insight.question}\n{markdown(cols, rows)}\nRead: {insight.reading}\n")
    if args.json:
        print(json.dumps(found, indent=2, default=str))
    return 0


def newest_bad_run(conn: sqlite3.Connection, ident: str | None) -> sqlite3.Row | None:
    if ident:
        sql = "SELECT * FROM runs WHERE ? IN (run_id, job_id) ORDER BY created DESC LIMIT 1"
        return conn.execute(sql, (ident,)).fetchone()
    return conn.execute("SELECT * FROM runs WHERE status != 'ok' ORDER BY created DESC LIMIT 1").fetchone()


def cmd_diagnose(args: argparse.Namespace) -> int:
    conn = database(args.db)
    run = newest_bad_run(conn, args.ident)
    if run is None:
        print(f"No run {args.ident}." if args.ident else "No failed or needs_review run.")
        return 1
    meta = json.loads(run["metadata_json"] or "{}")
    quality, timings = meta.get("quality") or {}, meta.get("timings") or {}
    events = [as_event(r) for r in event_page(conn, EventFilter(run=run["run_id"]), size=MAX_RUN_EVENTS).rows][::-1]
    started = [e.get("stage") for e in events if e["event"] == "stage.started"]
    stages = timings.get("stages") or {}
    slow = max(stages.items(), key=lambda kv: kv[1], default=("-", 0))
    page = conn.execute(
        "SELECT page, seconds, attempts FROM pages WHERE run_id = ? ORDER BY seconds DESC LIMIT 1", (run["run_id"],)
    ).fetchone()
    print(f"run        {run['run_id']}  job {run['job_id']}  {run['status']}  {run['file_type']}")
    if run["error_code"]:
        print(f"error      {run['error_code']}: {spec_for(run['error_code']).hint}")
        print(f"stage      {started[-1] if started else '(before read)'}")
    print(f"gates      {failed_gates(quality)}")
    print(f"slowest    stage {slow[0]} {slow[1]} s" + (f", page {page[0]} {page[1]} s x{page[2]}" if page else ""))
    bad = [e for e in events if e["level"] != "info"]
    print(f"events     {len(events)}, not info: {', '.join(e['event'] for e in bad) or 'none'}")
    job = find_job(args.out, run["run_id"])
    files = sorted(p.as_posix() for p in job.rglob("*") if p.suffix in (".md", ".txt", ".json")) if job else []
    print(f"read next  {', '.join(files[:MAX_FILES]) or 'no files kept: parse again with keep_files = always'}")
    print(f"           debug.py logs --run {run['run_id']}")
    return 0


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(description="Debug ocr-reader runs, logs and progress.")
    top.add_argument("--out", type=Path, default=Path("out"), help="output folder (default out)")
    top.add_argument("--db", type=Path, help="run database (default <out>/ocr-reader.db)")
    sub = top.add_subparsers(dest="cmd", required=True)
    for name, text in (("run", "metadata, files and events of one job"), ("diagnose", "why a run went wrong")):
        one = sub.add_parser(name, help=text)
        one.add_argument("ident", nargs="?", help="job_id or run_id (default newest)")
    logs = sub.add_parser("logs", help="page the event log or tail a server log")
    logs.add_argument("--server", choices=SERVERS)
    logs.add_argument("--previous", action="store_true", help="with --server: the log of the run before")
    for name in EventFilter.names():
        logs.add_argument(f"--{name}", help="e.g. job.failed or job.*" if name == "event" else None)
    logs.add_argument("-n", type=positive, default=40, help="events or lines on the page (default 40)")
    logs.add_argument("--before", type=event_id, help="events before this id")
    progress = sub.add_parser("progress", help="jobs in progress")
    insights = sub.add_parser("insights", help="ready-made questions about the logs")
    insights.add_argument("name", nargs="?")
    insights.add_argument("--all", action="store_true", help=f"first {DIGEST_ROWS} rows of each with an answer")
    insights.add_argument("--days", type=positive, default=DEFAULT_DAYS)
    for p in (logs, progress, insights):
        p.add_argument("--json", action="store_true")
    return top


def event_id(text: str) -> int:
    value = int(text)
    if not 0 <= value < 2**63:
        raise argparse.ArgumentTypeError("not an event id")
    return value


def positive(text: str) -> int:
    value = int(text)
    if not 1 <= value <= MAX_LINES:
        raise argparse.ArgumentTypeError(f"must be 1 to {MAX_LINES}")
    return value


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    args.db = args.db or args.out / "ocr-reader.db"
    if args.cmd == "run":
        return cmd_run(args.out, args.ident)
    commands = {"logs": cmd_logs, "progress": cmd_progress, "insights": cmd_insights, "diagnose": cmd_diagnose}
    try:
        return commands[args.cmd](args)
    except (sqlite3.Error, ValueError) as exc:
        print(f"Cannot read {args.db}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
