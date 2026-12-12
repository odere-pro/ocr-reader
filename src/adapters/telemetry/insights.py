"""Ready-made questions to the run database, for the debug skill and the dashboard's SQL page.

Read-only, over the last ``:days`` days. The answers hold ids, codes, counts and times: never a file name, a bank name
or the text of an event, so they can be quoted.

``reading`` tells how to read the answer.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from adapters.telemetry.queries import read_only_query

DEFAULT_DAYS = 7
MAX_DAYS = 3650
GROUPS = ("Health", "Failures", "Speed", "Quality", "Usage")


@dataclass(frozen=True)
class Insight:
    name: str
    group: str
    question: str
    reading: str
    sql: str

    def text(self, days: int = DEFAULT_DAYS) -> str:
        """The query with the days written in, to run by hand."""
        return self.sql.replace(":days", str(days))


def _sql(text: str) -> str:
    """Short names: ``$since``; ``$fields`` and ``$meta`` (JSON columns, empty when they hold no valid JSON)."""
    for name, value in (
        ("$since", "strftime('%Y-%m-%dT%H:%M:%S', 'now', '-' || :days || ' days')"),
        ("$before", "strftime('%Y-%m-%dT%H:%M:%S', 'now', '-' || (2 * :days) || ' days')"),
        ("$fields", "(CASE WHEN json_valid(e.fields_json) THEN e.fields_json ELSE '{}' END)"),
        ("$meta", "(CASE WHEN json_valid(r.metadata_json) THEN r.metadata_json ELSE '{}' END)"),
    ):
        text = text.replace(name, value)
    return text.strip()


INSIGHTS = tuple(
    Insight(name, group, question, reading, _sql(sql))
    for group, name, question, reading, sql in (
        (
            "Health", "event-volume", "How much is logged, and how serious is it?",
            "A jump in warnings or errors on one day is the place to look.",
            """SELECT substr(e.ts, 1, 10) AS day, e.level, COUNT(*) AS events FROM events e
WHERE e.ts >= $since GROUP BY day, e.level ORDER BY day DESC, events DESC""",
        ),
        (
            "Health", "errors-by-day", "Do failures grow?", "Compare the rate of each day, not the count.",
            """SELECT substr(r.created, 1, 10) AS day, COUNT(*) AS runs, SUM(r.status = 'failed') AS failed,
ROUND(AVG(r.status = 'failed'), 3) AS failure_rate FROM runs r
WHERE r.created >= $since GROUP BY day ORDER BY day DESC""",
        ),
        (
            "Health", "error-bursts", "When did many errors come at once?",
            "Three or more errors in one hour. One event name means one cause.",
            """SELECT substr(e.ts, 1, 13) AS hour, e.event, COUNT(*) AS errors, MAX(e.run_id) AS one_run FROM events e
WHERE e.level IN ('error', 'critical') AND e.ts >= $since
GROUP BY hour, e.event HAVING errors >= 3 ORDER BY errors DESC""",
        ),
        (
            "Health", "server-warnings", "What do the servers complain about?",
            "Logger names only. Open the event in the dashboard for its message.",
            """SELECT e.event, e.level, COUNT(*) AS lines, MAX(e.ts) AS last_seen FROM events e
WHERE e.event LIKE 'log.%' AND e.level != 'info' AND e.ts >= $since
GROUP BY e.event, e.level ORDER BY lines DESC""",
        ),
        (
            "Health", "telemetry-failures", "Did the app fail to save or record something?",
            "Any row means lost files or numbers: check the disk and the database.",
            """SELECT e.event, COUNT(*) AS times, MAX(e.ts) AS last_seen, MAX(e.run_id) AS one_run FROM events e
WHERE e.event IN ('store.error', 'recorder.error', 'job.cache_error') AND e.ts >= $since
GROUP BY e.event ORDER BY times DESC""",
        ),
        (
            "Failures", "top-errors", "Why do files fail?", "Start with the first row; docs/errors.md explains it.",
            """SELECT r.error_code, r.file_type, COUNT(*) AS runs, MAX(r.created) AS last_seen, MAX(r.run_id) AS one_run
FROM runs r WHERE r.error_code IS NOT NULL AND r.created >= $since
GROUP BY r.error_code, r.file_type ORDER BY runs DESC""",
        ),
        (
            "Failures", "repeat-failures", "Which file fails again and again?",
            "The same job id is the same file and options, so it will not heal by itself.",
            """SELECT r.job_id, r.error_code, r.file_type, COUNT(*) AS runs, MAX(r.created) AS last_seen FROM runs r
WHERE r.status = 'failed' AND r.created >= $since
GROUP BY r.job_id, r.error_code HAVING runs > 1 ORDER BY runs DESC""",
        ),
        (
            "Failures", "failing-gates", "Which check stops files?", "The first gate costs the most reviews.",
            """SELECT g.value ->> '$.name' AS gate, COUNT(*) AS runs, MAX(r.run_id) AS one_run
FROM runs r, json_each($meta, '$.quality.gates') g
WHERE g.value ->> '$.passed' = 0 AND COALESCE(g.value ->> '$.applicable', 1) = 1 AND r.created >= $since
GROUP BY gate ORDER BY runs DESC""",
        ),
        (
            "Failures", "failed-stage", "In which step do files fail?",
            "read: the file. extract: the pages or the model. transform: the columns and checks.",
            """SELECT COALESCE((SELECT $fields ->> '$.stage' FROM events e WHERE e.run_id = r.run_id
AND e.event = 'stage.started' ORDER BY e.id DESC LIMIT 1), '(before read)') AS stage, r.error_code, COUNT(*) AS runs
FROM runs r WHERE r.status = 'failed' AND r.created >= $since
GROUP BY stage, r.error_code ORDER BY runs DESC""",
        ),
        (
            "Speed", "slow-stages", "Which step got slower?",
            "now_s is this period and before_s the same time before it.",
            """SELECT $fields ->> '$.stage' AS stage, SUM(e.ts >= $since) AS runs,
ROUND(AVG(CASE WHEN e.ts >= $since THEN $fields ->> '$.seconds' END), 3) AS now_s,
ROUND(AVG(CASE WHEN e.ts < $since THEN $fields ->> '$.seconds' END), 3) AS before_s,
MAX(CASE WHEN e.ts >= $since THEN $fields ->> '$.seconds' END) AS slowest_s FROM events e
WHERE e.event = 'stage.finished' AND e.ts >= $before GROUP BY stage ORDER BY now_s DESC""",
        ),
        (
            "Speed", "slow-pages", "Which pages took longest?", "Many attempts mean a page that is hard to read.",
            """SELECT p.run_id, p.page, p.method, p.model, p.seconds, p.attempts, p.warnings
FROM pages p JOIN runs r ON r.run_id = p.run_id
WHERE p.seconds > 0 AND r.created >= $since ORDER BY p.seconds DESC LIMIT 20""",
        ),
        (
            "Speed", "slowest-runs", "Which runs took longest?", "Compare seconds per page: a long file is not slow.",
            """SELECT r.run_id, r.file_type, r.pages, r.model_calls, r.total_s,
ROUND(r.total_s / MAX(COALESCE(r.pages, 1), 1), 2) AS s_per_page
FROM runs r WHERE r.created >= $since ORDER BY r.total_s DESC LIMIT 20""",
        ),
        (
            "Speed", "model-speed", "How fast is the model, day by day?",
            "Slower with the same model means a busy machine or bigger pages.",
            """SELECT substr(r.created, 1, 10) AS day, p.model, COUNT(*) AS pages, ROUND(AVG(p.seconds), 1) AS avg_s,
ROUND(MAX(p.seconds), 1) AS max_s, ROUND(AVG(p.attempts), 2) AS avg_attempts
FROM pages p JOIN runs r ON r.run_id = p.run_id
WHERE p.model IS NOT NULL AND r.created >= $since GROUP BY day, p.model ORDER BY day DESC""",
        ),
        (
            "Speed", "model-cost", "What does the model cost each day?",
            "Tokens and seconds of each model and role. Failed calls cost time too.",
            """SELECT substr(e.ts, 1, 10) AS day, $fields ->> '$.model' AS model, $fields ->> '$.role' AS role,
COUNT(*) AS calls, SUM($fields ->> '$.outcome' != 'ok') AS failed, SUM($fields ->> '$.tokens_in') AS tokens_in,
SUM($fields ->> '$.tokens_out') AS tokens_out, ROUND(SUM($fields ->> '$.seconds'), 1) AS seconds
FROM events e WHERE e.event = 'model.call' AND e.ts >= $since
GROUP BY day, model, role ORDER BY day DESC, seconds DESC""",
        ),
        (
            "Quality", "rereads", "How often is a page read again, and how?",
            "retry: sharper image. band: zoomed. page: told what was wrong.",
            """SELECT COALESCE($fields ->> '$.reading', '(not kept)') AS reading, COUNT(*) AS readings,
COUNT(DISTINCT e.run_id) AS runs FROM events e
WHERE e.event = 'page.reread' AND e.ts >= $since GROUP BY reading ORDER BY readings DESC""",
        ),
        (
            "Quality", "unknown-banks", "For which files is the bank not found?",
            "Add a rule to the bank registry for the first row.",
            """SELECT r.file_type, r.recipe_method, COUNT(*) AS runs, MAX(r.run_id) AS one_run FROM runs r
WHERE r.bank_known = 0 AND r.status != 'failed' AND r.created >= $since
GROUP BY r.file_type, r.recipe_method ORDER BY runs DESC""",
        ),
        (
            "Quality", "recipe-misses", "Which files need the model for their columns?",
            "Many model runs and few saved recipes: a layout that is not learned.",
            """SELECT r.file_type, COALESCE(r.recipe_method, 'none') AS method, COUNT(*) AS runs,
SUM(r.recipe_saved) AS saved, ROUND(AVG(r.recipe_revisions), 2) AS avg_revisions FROM runs r
WHERE COALESCE(r.recipe_method, 'none') IN ('model', 'none') AND r.created >= $since
GROUP BY r.file_type, method ORDER BY runs DESC""",
        ),
        (
            "Quality", "north-star-drivers", "What holds the straight-through rate down?",
            "Not verified: look at failing-gates. No bank: look at unknown-banks.",
            """SELECT r.file_type, COUNT(*) AS runs, ROUND(AVG(r.straight_through), 3) AS straight_through_rate,
SUM(r.status = 'failed') AS failed, SUM(r.status != 'failed' AND r.data_verified = 0) AS not_verified,
SUM(r.status != 'failed' AND r.bank_known = 0) AS no_bank
FROM runs r WHERE r.created >= $since GROUP BY r.file_type ORDER BY SUM(r.straight_through = 0) DESC""",
        ),
        (
            "Usage", "cache-hits", "How many files were not read again?", "Cached jobs cost no time and make no run.",
            """SELECT substr(e.ts, 1, 10) AS day, SUM(e.event = 'job.cached') AS cached,
SUM(e.event = 'job.started') AS parsed FROM events e
WHERE e.event IN ('job.cached', 'job.started') AND e.ts >= $since GROUP BY day ORDER BY day DESC""",
        ),
        (
            "Usage", "by-interface", "Where do files come from, and how do they end?",
            "One entry point with more failures points at its caller.",
            """SELECT COALESCE(r.interface, '(unknown)') AS interface, COUNT(*) AS runs,
SUM(r.status = 'failed') AS failed, SUM(r.status = 'needs_review') AS needs_review,
ROUND(AVG(r.total_s), 2) AS avg_s FROM runs r
WHERE r.created >= $since GROUP BY interface ORDER BY runs DESC""",
        ),
        (
            "Usage", "stalled-jobs", "Which jobs started and never ended?",
            "quiet_min over 11: the process ended, or the job waits for the model.",
            """SELECT s.run_id, MIN(e.ts) AS started, MAX(e.ts) AS last_event,
ROUND((julianday('now') - julianday(MAX(e.ts))) * 1440, 1) AS quiet_min, COUNT(*) AS events
FROM events s JOIN events e ON e.run_id = s.run_id WHERE s.event = 'job.started' AND s.ts >= $since
AND NOT EXISTS (SELECT 1 FROM runs r WHERE r.run_id = s.run_id)
AND NOT EXISTS (SELECT 1 FROM events t WHERE t.run_id = s.run_id
AND t.event IN ('job.finished', 'job.failed', 'job.aborted'))
GROUP BY s.run_id ORDER BY last_event DESC""",
        ),
    )
)  # fmt: skip
BY_NAME = {i.name: i for i in INSIGHTS}


def run_insight(conn: sqlite3.Connection, insight: Insight, days: int = DEFAULT_DAYS) -> tuple[list[str], list[tuple]]:
    """The columns and rows of the answer."""
    if not 1 <= days <= MAX_DAYS:
        raise ValueError(f"days must be 1 to {MAX_DAYS}")
    return read_only_query(conn, insight.sql, {"days": days})
