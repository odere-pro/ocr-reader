from __future__ import annotations

MAX_TIP = 200

KINDS = {
    "input": "What we put in or do. These numbers push the north star up or down.",
    "counter": "What must not get worse while the north star grows: errors, delays and extra work.",
}

COLUMNS = {
    "ts": "When the event was written, in UTC.",
    "created": "When the run started, in UTC.",
    "level": "How serious it is: info, warning, error or critical.",
    "event": "What happened. Click it to see all the details.",
    "run_id": "The id of one reading of one file. Click it to open the run.",
    "job_id": "The id of the file and its options. The same file gives the same job id.",
    "status": "ok: all checks passed. needs_review: a person should look. failed: nothing was read.",
    "error_code": "A fixed name of the reason a run failed. The list is in docs/errors.md.",
    "filename": "The name of the file. The container log keeps no file names.",
    "file_type": "What the file really is, found from its bytes and not from its name.",
    "pages": "How many pages the file has.",
    "page": "The page number in the file.",
    "bank": "The bank that was found. Empty when it is not known.",
    "bank_method": "How the bank was found: by a rule, by the model, or not at all.",
    "method": "How the rows were found: a saved recipe, known column names, or the model.",
    "recipe_method": "How the rows were found: a saved recipe, known column names, or the model.",
    "rows": "How many transactions were read.",
    "parse_errors": "Rows that could not be read.",
    "balance_breaks": "Rows where the balance does not follow from the row before. 0 is good.",
    "balance_pass_rate": "Share of rows whose balance follows from the row before. 1 is perfect.",
    "straight_through": "1: the file needs no person. The data is checked and the bank is known.",
    "straight_through_rate": "Share of files that need no person. Higher is better.",
    "accuracy": "Share of values that match a known answer. Empty when there is no answer to compare with.",
    "total_s": "Seconds from start to end.",
    "seconds": "Seconds this took.",
    "jobs": "How many files.",
    "interface": "Where the file came from: cli, api, mcp or worker.",
    "model": "The local model that read the page.",
    "setting": "The name in the config file.",
    "value": "What is in use.",
    "default": "What it is when the config file does not name it.",
    "changed": "yes when it is not the default.",
    "role": "What the model was asked: vision reads a page, identify_bank names the bank, draft_recipe maps columns.",
    "calls": "How often the model was asked.",
    "failed": "Calls that gave no usable answer.",
    "tokens_in": "Text pieces the model read. Empty when the server did not say.",
    "tokens_out": "Text pieces the model wrote. Empty when the server did not say.",
    "avg_seconds": "Average seconds.",
    "total_seconds": "All seconds together.",
    "outcome": "ok, or the error code.",
    "attempts": "How many times the page was read. More than 1 means the first try was not clean.",
    "warnings": "Things on the page that looked wrong.",
    "health": "ok when the service answered its own check in the last two minutes.",
    "service": "The name of the server.",
    "seen": "When the service was last checked, in UTC.",
    "last_seen": "When this last happened, in UTC.",
    "stage": "The step it is in: read, extract, transform or save.",
    "state": "running, cancelling, or stalled: no event for 11 minutes. It waits for the model, or its process ended.",
}

SHARED_FILTERS = {
    "since": "Nothing before this time, in UTC.",
    "until": "Nothing after this time, in UTC. The minute itself is included.",
    "size": "How many lines on one page.",
}

LOG_FILTERS = {
    "level": "Show only events of this level.",
    "event": "The event name. End it with * for all that start so, for example job.*",
    "run": "Show only one run. Paste its run id.",
    "job": "Show only one job. Paste its job id.",
    "trace": "Show only one request. Paste its trace id.",
    "text": "Show events that have this text in the name or the details. Upper and lower case are the same.",
    **SHARED_FILTERS,
}

RUN_FILTERS = {
    "status": "Show only runs with this result.",
    "bank": "Show only runs of this bank. (none) means no bank was found.",
    "file_type": "Show only files of this type.",
    "error_code": "Show only runs that failed for this reason. (none) means no error.",
    "interface": "Show only files that came in this way.",
    "text": "Show runs with this text in the file name, run id or job id.",
    **SHARED_FILTERS,
}
