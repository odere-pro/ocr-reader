"""SQLite run-store schema: tables, metric views, the run column list, connection setup and in-place upgrade."""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL,
    created TEXT NOT NULL,
    status TEXT NOT NULL,
    error_code TEXT,
    filename TEXT,
    file_type TEXT,
    size_bytes INTEGER,
    pages INTEGER,
    bank TEXT,
    bank_method TEXT,
    bank_confidence REAL,
    recipe_id TEXT,
    recipe_method TEXT,
    recipe_saved INTEGER,
    recipe_revisions INTEGER,
    model TEXT,
    models_used TEXT,
    rows INTEGER,
    parse_errors INTEGER,
    error_rate REAL,
    skipped_lines INTEGER,
    failed_pages INTEGER,
    balance_links INTEGER,
    balance_breaks INTEGER,
    balance_pass_rate REAL,
    straight_through INTEGER,
    data_verified INTEGER,
    bank_known INTEGER,
    date_flags INTEGER,
    gate_failures INTEGER,
    review_reasons TEXT,
    estimated_quality REAL,
    accuracy REAL,
    total_s REAL,
    ocr_pages INTEGER,
    ocr_retries INTEGER,
    model_calls INTEGER,
    tool_version TEXT,
    tokens_in INTEGER,
    tokens_out INTEGER,
    model_seconds REAL,
    trace_id TEXT,
    interface TEXT,
    metadata_json TEXT
);
CREATE INDEX IF NOT EXISTS runs_created ON runs(created);
CREATE INDEX IF NOT EXISTS runs_job ON runs(job_id);

CREATE TABLE IF NOT EXISTS pages (
    run_id TEXT NOT NULL,
    page INTEGER NOT NULL,
    method TEXT,
    model TEXT,
    seconds REAL,
    attempts INTEGER,
    tables INTEGER,
    rows INTEGER,
    warnings INTEGER,
    PRIMARY KEY (run_id, page, method)
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    run_id TEXT,
    job_id TEXT,
    event TEXT NOT NULL,
    level TEXT NOT NULL,
    fields_json TEXT
);
CREATE INDEX IF NOT EXISTS events_run ON events(run_id);
CREATE INDEX IF NOT EXISTS events_ts ON events(ts);
CREATE INDEX IF NOT EXISTS events_event ON events(event, id);
CREATE INDEX IF NOT EXISTS events_level ON events(level, id);

-- Last self-check of each server process.
CREATE TABLE IF NOT EXISTS services (
    name TEXT PRIMARY KEY,
    seen TEXT NOT NULL,
    ok INTEGER NOT NULL,
    detail TEXT
);

-- Jobs that were asked to stop, by another process than their own.
CREATE TABLE IF NOT EXISTS cancel_requests (
    run_id TEXT PRIMARY KEY,
    asked TEXT NOT NULL
);

-- North star + headline counters over all runs.
CREATE VIEW IF NOT EXISTS v_kpi AS
SELECT
    COUNT(*)                                                    AS jobs,
    ROUND(AVG(straight_through), 4)                             AS straight_through_rate,
    ROUND(AVG(data_verified), 4)                                AS data_verified_rate,
    ROUND(AVG(bank_known), 4)                                   AS bank_known_rate,
    SUM(date_flags)                                             AS date_flags,
    ROUND(AVG(status = 'failed'), 4)                            AS failure_rate,
    ROUND(AVG(status = 'needs_review'), 4)                      AS needs_review_rate,
    ROUND(AVG(accuracy), 4)                                     AS avg_accuracy,
    SUM(accuracy IS NOT NULL)                                   AS scored_jobs,
    ROUND(AVG(CASE WHEN status != 'failed' THEN bank IS NULL END), 4) AS unknown_bank_rate,
    ROUND(SUM(total_s) / NULLIF(SUM(COALESCE(pages, 1)), 0), 2) AS seconds_per_page,
    ROUND(AVG(total_s), 2)                                      AS avg_job_seconds,
    SUM(rows)                                                   AS transactions,
    SUM(COALESCE(pages, 0))                                     AS pages,
    SUM(ocr_pages)                                              AS ocr_pages,
    SUM(model_calls)                                            AS model_calls,
    SUM(tokens_in)                                              AS tokens_in,
    SUM(tokens_out)                                             AS tokens_out,
    ROUND(SUM(model_seconds), 1)                                AS model_seconds,
    SUM(ocr_retries)                                            AS ocr_retries,
    SUM(parse_errors)                                           AS parse_errors,
    SUM(skipped_lines)                                          AS skipped_lines
FROM runs;

CREATE VIEW IF NOT EXISTS v_daily AS
SELECT substr(created, 1, 10) AS day,
       COUNT(*) AS jobs,
       SUM(status = 'ok') AS ok,
       SUM(status = 'needs_review') AS needs_review,
       SUM(status = 'failed') AS failed,
       ROUND(AVG(straight_through), 4) AS straight_through_rate,
       ROUND(AVG(data_verified), 4) AS data_verified_rate,
       ROUND(AVG(total_s), 2) AS avg_job_seconds,
       ROUND(AVG(accuracy), 4) AS avg_accuracy
FROM runs GROUP BY day ORDER BY day;

-- Input metrics: what goes in and how it is handled.
CREATE VIEW IF NOT EXISTS v_input_mix AS
SELECT file_type, COUNT(*) AS jobs,
       ROUND(1.0 * COUNT(*) / (SELECT COUNT(*) FROM runs), 4) AS share,
       ROUND(AVG(pages), 1) AS avg_pages,
       ROUND(AVG(size_bytes) / 1024.0, 1) AS avg_kb,
       ROUND(AVG(total_s), 2) AS avg_seconds,
       ROUND(AVG(straight_through), 4) AS straight_through_rate
FROM runs GROUP BY file_type ORDER BY jobs DESC;

-- How each file was converted: a stored recipe (no AI), known column names (no AI) or a model-drafted recipe.
CREATE VIEW IF NOT EXISTS v_recipe_methods AS
SELECT COALESCE(recipe_method, 'none') AS method, COUNT(*) AS jobs,
       ROUND(AVG(model_calls), 2) AS avg_model_calls,
       SUM(recipe_saved) AS recipes_saved,
       ROUND(AVG(straight_through), 4) AS straight_through_rate
FROM runs GROUP BY method ORDER BY jobs DESC;

CREATE VIEW IF NOT EXISTS v_recipes AS
SELECT recipe_id, recipe_method, COUNT(*) AS jobs, MAX(created) AS last_used,
       ROUND(AVG(data_verified), 4) AS verified_rate
FROM runs WHERE recipe_id IS NOT NULL GROUP BY recipe_id, recipe_method ORDER BY jobs DESC;

CREATE VIEW IF NOT EXISTS v_banks AS
SELECT COALESCE(bank, '(unknown)') AS bank, bank_method, COUNT(*) AS jobs,
       ROUND(AVG(bank_confidence), 3) AS avg_confidence,
       ROUND(AVG(straight_through), 4) AS straight_through_rate
FROM runs GROUP BY bank, bank_method ORDER BY jobs DESC;

-- Counter metrics (guardrails).
CREATE VIEW IF NOT EXISTS v_errors AS
SELECT error_code, COUNT(*) AS jobs, MAX(created) AS last_seen
FROM runs WHERE error_code IS NOT NULL GROUP BY error_code ORDER BY jobs DESC;

CREATE VIEW IF NOT EXISTS v_interfaces AS
SELECT COALESCE(interface, '(unknown)') AS interface, COUNT(*) AS jobs, SUM(status = 'failed') AS failed,
       ROUND(AVG(straight_through), 4) AS straight_through_rate, MAX(created) AS last_seen
FROM runs GROUP BY interface ORDER BY jobs DESC;

CREATE VIEW IF NOT EXISTS v_models AS
SELECT model, COUNT(*) AS pages, ROUND(AVG(seconds), 2) AS avg_seconds,
       ROUND(AVG(attempts), 2) AS avg_attempts, ROUND(AVG(warnings > 0), 4) AS warning_rate
FROM pages WHERE model IS NOT NULL GROUP BY model ORDER BY pages DESC;

-- One row per call in the log: gone after a log reset, while the totals of each run stay in runs.
CREATE VIEW IF NOT EXISTS v_model_calls AS
SELECT f ->> '$.model' AS model, f ->> '$.role' AS role, COUNT(*) AS calls,
       SUM(f ->> '$.outcome' != 'ok') AS failed,
       SUM(f ->> '$.tokens_in') AS tokens_in, SUM(f ->> '$.tokens_out') AS tokens_out,
       ROUND(AVG(f ->> '$.seconds'), 2) AS avg_seconds, ROUND(SUM(f ->> '$.seconds'), 1) AS total_seconds
FROM (SELECT CASE WHEN json_valid(fields_json) THEN fields_json ELSE '{}' END AS f
      FROM events WHERE event = 'model.call')
GROUP BY 1, 2 ORDER BY calls DESC;
"""


RUN_COLUMNS = [
    (m.group(1), m.group(2))
    for m in re.finditer(r"^\s+(\w+) (TEXT|INTEGER|REAL)\b", SCHEMA.split("CREATE TABLE IF NOT EXISTS pages")[0], re.M)
]


def connect(path: Path, read_only: bool = False) -> sqlite3.Connection:
    if read_only:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
        conn.execute("PRAGMA query_only = ON")
    else:
        conn = sqlite3.connect(path, check_same_thread=False)
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
        conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.row_factory = sqlite3.Row
    return conn


def migrate(conn: sqlite3.Connection) -> None:
    """Older databases: add new run columns, and drop views so the current definitions are recreated."""
    exists = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='runs'").fetchone()
    if exists:
        have = {r[1] for r in conn.execute("PRAGMA table_info(runs)")}
        for col, kind in RUN_COLUMNS:
            if col not in have:
                conn.execute(f"ALTER TABLE runs ADD COLUMN {col} {kind}")
    for (view,) in conn.execute("SELECT name FROM sqlite_master WHERE type='view'").fetchall():
        conn.execute(f"DROP VIEW IF EXISTS {view}")
