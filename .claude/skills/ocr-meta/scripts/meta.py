"""Query development metadata: run store, system limits and golden cassettes.

Usage: uv run python .claude/skills/ocr-meta/scripts/meta.py [--db PATH]
       runs|errors|banks|models|sql|limits|cassettes ...
Read-only: opens the run store read-only and never writes to ``out/``.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from adapters.telemetry.queries import read_only_query, summary
from adapters.telemetry.sqlite import open_read_only

ROOT = Path(__file__).resolve().parents[4]
LIMITS = ROOT / "docs" / "limits.md"
CASSETTES = ROOT / "tests" / "cassettes"
GOLDEN = ROOT / "tests" / "golden"
RUN_COLUMNS = "created, filename, status, error_code, rows, accuracy, total_s"


def _cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        value = round(value, 4)
    return str(value).replace("|", "\\|").replace("\n", " ")


def render(cols: list[str], rows: list[tuple]) -> str:
    """Markdown table; a note when there are no rows."""
    if not cols:
        return "(no columns)"
    lines = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    lines += ["| " + " | ".join(_cell(v) for v in r) + " |" for r in rows]
    if not rows:
        lines.append("(no rows)")
    return "\n".join(lines)


def _connect(db: Path) -> sqlite3.Connection:
    if not db.is_file():
        raise SystemExit(f"No database at {db}. Run a parse first or pass --db PATH.")
    return open_read_only(db)


def cmd_runs(conn: sqlite3.Connection, n: int) -> str:
    kpi = summary(conn)
    out = ["## Summary", render(list(kpi), [tuple(kpi.values())]), "", f"## Last {n} runs"]
    cols, rows = read_only_query(conn, f"SELECT {RUN_COLUMNS} FROM runs ORDER BY created DESC LIMIT {int(n)}")  # noqa: S608  # n is an int
    return "\n".join([*out, render(cols, rows)])


def cmd_view(conn: sqlite3.Connection, view: str) -> str:
    return render(*read_only_query(conn, f"SELECT * FROM {view}"))  # noqa: S608  # fixed view names


def cmd_limits(topic: str | None) -> str:
    """Rows of docs/limits.md (limits and access rules, each with its test), filtered by ``topic``."""
    rows = [
        f"{LIMITS.relative_to(ROOT)}:{i}: {line}"
        for i, line in enumerate(LIMITS.read_text().splitlines(), 1)
        if "`tests/" in line and (not topic or topic.lower() in line.lower())
    ]
    return "\n".join(rows) or f"No row matches {topic!r}."


def cmd_cassettes() -> str:
    names = sorted({p.name for d in (CASSETTES, GOLDEN) if d.is_dir() for p in d.iterdir()})
    rows = []
    for name in names:
        meta = GOLDEN / name / "metadata.json"
        status = ""
        if meta.is_file():
            status = str(json.loads(meta.read_text()).get("status", ""))
        rows.append(
            (
                name,
                "present" if (CASSETTES / name).exists() else "missing",
                "present" if (GOLDEN / name).exists() else "missing",
                status,
            )
        )
    return render(["file", "cassette", "golden", "golden status"], rows)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    p.add_argument("--db", type=Path, default=Path("out/ocr-reader.db"), help="run store (default out/ocr-reader.db)")
    sub = p.add_subparsers(dest="cmd", required=True)
    runs = sub.add_parser("runs", help="KPI summary and the last N runs")
    runs.add_argument("-n", type=int, default=20)
    for name, helptext in (("errors", "v_errors"), ("banks", "v_banks"), ("models", "v_models")):
        sub.add_parser(name, help=helptext)
    sub.add_parser("sql", help="one read-only SELECT").add_argument("query")
    sub.add_parser("limits", help="docs/limits.md rows, or the ones matching a topic").add_argument("topic", nargs="?")
    sub.add_parser("cassettes", help="cassettes vs golden files")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "limits":
        print(cmd_limits(args.topic))
        return 0
    if args.cmd == "cassettes":
        print(cmd_cassettes())
        return 0
    conn = _connect(args.db)
    try:
        if args.cmd == "runs":
            print(cmd_runs(conn, args.n))
        elif args.cmd == "sql":
            print(render(*read_only_query(conn, args.query)))
        else:
            print(cmd_view(conn, f"v_{args.cmd}"))
    except (ValueError, sqlite3.Error) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
