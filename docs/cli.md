---
description: "CLI reference: the commands, the dashboard, the metrics and the logs."
tags: [spec, docs]
timestamp: 2026-12-06T22:22:04Z
---

# CLI, dashboard, metrics and logs

The `ocr-reader` command parses statements, manages recipes and starts the local servers.

## Quickstart

```bash
uv run ocr-reader statement.pdf
uv run ocr-reader parse samples/formats --expected-suffix .truth.csv
uv run ocr-reader doctor
uv run ocr-reader dash --db out/ocr-reader.db
```

- **Bare path:** `ocr-reader <file>` runs `parse <file>`. `main()` inserts `parse` when the first argument is an existing path.
- **Progress:** on stderr, one start line, then one live line for each file: its place (`[2/3]`), its stage in words and the time. When the file ends, one line stays: `✓` verified, `!` needs review, `✗` failed with the reason in words.
- **Output:** a table row per file and each review reason as a sentence with its gate name. Then a count of each result and the job folder of each file under `out/<job_id>/`. `src/adapters/cli/wording.py` holds the words.
- **Pipes:** `--format json` prints the report, `--format csv` the parsed CSV. One file, never a folder. Reasons and the loading indicator go to stderr.
- **Failed file:** stdout stays empty with `json` and `csv`. The exit code is the same as with `table`.
- **Network guard:** the CLI function `_secure` blocks every non-loopback connection for every command, `serve-api` and `serve-mcp` included.
- **Offline guard:** `parse`, `rebuild`, `inspect` and `validate` also run with `offline_guard=True`.

## Commands

| Command | Main options (default) | Purpose |
|---|---|---|
| `parse` | `input`, `--out/-o` (`out`), `--config/-c`, `--model`, `--expected`, `--expected-suffix`, `--dialect`, `--wide`, `--pages/-p`, `--agents/--no-agents`, `--learn/--no-learn`, `--force-ocr`, `--day-first/--month-first`, `--currency`, `--timeout`, `--use-cache/--no-cache`, `--format` (`table`, `json`, `csv`), `--share-run/--no-share-run` (`OCR_READER_SHARE_RUN`), `--m1-32gb` | Parse files or folders. |
| `share-runs` | `--out/-o` (`out`) | Show the runs in `runs.jsonl` on the container dashboard. Exit 1 if one was not shared. |
| `inspect` | `file`, `--out/-o`, `--config/-c`, `--m1-32gb` | File type, bank, header and rows. No model call. |
| `validate` | `file`, `--out/-o`, `--config/-c`, `--currency`, `--m1-32gb` | Check a CSV, standard or bank columns. No model call. |
| `rebuild` | `job_dir`, `--out/-o`, `--expected`, `--config/-c` | Rebuild a report offline from saved model I/O. Nothing is learned. Needs `raw/` in the job folder: it exists only if `keep_files` kept it (default `problems`), else exit 1. It runs with `keep_files = "always"` and never changes the files it read. |
| `recipes list` | `--config/-c` | Built-in and learned recipes. |
| `recipes show` | `recipe_id`, `--config/-c` | Print a recipe as TOML. |
| `recipes test` | `recipe_id`, `--config/-c` | Replay regression samples with no model. |
| `doctor` | `--config/-c`, `--m1-32gb` | Check the model server is local, has the model and runs it on this computer. Warn about its build. Replay every recipe. |
| `serve-api` | `--host` (`127.0.0.1`), `--port` (`8000`), `--config/-c`, `--reload` | Start the REST API. See [interfaces.md](interfaces.md). |
| `serve-mcp` | `--transport` (`stdio`), `--host`, `--port` (`8090`), `--root`, `--config/-c` | Start the MCP server. See [interfaces.md](interfaces.md). |
| `dash` | `--db` (`ocr-reader.db` in `out/`), `--port` (`8771`), `--config/-c` | Local dashboard. Stops on Ctrl+C or SIGTERM. |
| `servers start\|stop\|restart\|status` | `names` (`api mcp dash`), `--out/-o` (`out`), `--take-over` (`start`, `restart`), `--grace` (`10.0`, `stop`), `--json` (`status`) | Run the servers in the background. See [servers.md](servers.md). |

- **Share run:** `parse --share-run` sends the run to `127.0.0.1:$OCR_READER_API_PORT` (default 8000). It sends no file name, hash or document text. A server that is down is a note, never a failed file.
- **Extras:** `serve-api` and `serve-mcp` print the `uv sync --extra` command and exit 2 when the extra is missing.
- **Loopback only:** `serve-api` and `serve-mcp --transport streamable-http` refuse a non-loopback `--host` and exit 2.
- **Keep files:** `keep_files` (`problems`, `always`, `never`; default `problems`) sets which runs leave `raw/` and `debug/`. They stay in the job folder. `problems` keeps `failed` and `needs_review` runs; `never` keeps none. Use `always` before `rebuild` of an `ok` run.
- **Home paths:** a leading `~` in a configuration path (`out_dir`, `recipes_dir`, `events_file`, `run_db`, `extra_bank_registries`) expands to the home folder.
- **Configuration:** `--config` takes a TOML file. `serve-api` and `dash` also read `OCR_READER_CONFIG`. See [models.md](models.md) and `ocr-reader.toml.example`.
- **Out folder:** `--out` (default `out`) always wins over `out_dir` of the TOML in `parse`, `inspect`, `validate` and `rebuild`.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | `parse`, `inspect`, `validate` ok: every file verified. |
| 1 | `parse`: a file failed. Also `storage_error` and `internal`. |
| 2 | `needs_review` (`parse`, `validate`), a missing extra, a wrong argument or an invalid `--config` file (not `serve-api`). |
| 3 | Bad input file: `empty_file`, `file_too_large`, `unsupported_file`, `encrypted_file`. |
| 4 | File read, no statement found: `no_table_found`, `mapping_failed`, `ocr_failed`. |
| 5 | Model problem: `model_unavailable`, `untrusted_server`, `model_error`. |
| 64 | `invalid_request`. |
| 78 | `configuration`, `protocol_mismatch`, `model_route_refused`, `model_key_missing`, `model_not_evaluated`, also a cloud model or a remote model host in the `--config` file (`serve-mcp`: 2). |
| 124 | `timeout`. |
| 130 | `cancelled`. |

- **Source:** `inspect` and `validate` exit with the exit code of the error from `EXIT_CODES` (`src/adapters/cli/exits.py`). Per-code detail: [errors.md](errors.md).
- **`parse` exits:** 1 if any file failed, else 2 if any needs review, else 0. One failed file alone exits with its `EXIT_CODES` value. A model that does not run on this computer ends the command with 78.
- **`rebuild` exits:** the `EXIT_CODES` value of a failed run, 1 when the job kept no raw file, else 0.
- **`doctor`, `recipes`, `servers`:** exit 1 when a check fails. They also exit 1 when a recipe id is unknown or a server did not come up. Else they exit 0. An unknown server name exits 2.

## Dashboard

- **Pages:** Overview, Progress, Runs, Logs, Metrics, SQL, `Config`, API page (Swagger) and MCP Inspector. Each has its own address, and filters stay in it.
- **Address:** `http://127.0.0.1:8771`. Loopback only. Any other host raises `ValueError`.
- **Overview:** 6 numbers, running jobs, services and recent runs. Two charts show the jobs and the straight-through rate of the last 7 days with runs.
- **Metrics:** the other numbers, the results of each day and 8 tables. The tables show input mix, conversion methods, recipes, banks, errors, models, model calls by role and entry points.
- **Progress:** stage, page and time of each running job, with a button to cancel it. The page asks for new data every 2 s.
- **Stalled:** a job without an event for 660 s. It waits for the model, or its process ended.
- **Runs:** filter by status, bank, file type, error code, entry point, text and UTC time.
- **Logs:** filter by level, event (`job.*` for a family), run, job, trace, text and UTC time. Pages of 25, 50, 100 or 200 events. Click an event name to see all of its JSON.
- **Per run:** facts, page table, model calls, event log and `metadata.json`. The page asks for new data every 2 s while its run is in progress.
- **`Config`:** the settings as the dashboard read them, and a button that checks the local model. The page changes no setting.
- **MCP Inspector:** on or off in the container only, see [container.md](container.md). On the host run `make server mcp`.
- **SQL box:** only `SELECT`, `WITH`, `VALUES` and `EXPLAIN`, on a read-only connection. At most 500 rows and 3 s. Ready-made questions are links.
- **Help texts:** visible text at each number. `Columns of ...` above a table explains its columns. `How the filters work` explains each filter.
- **Dark and light mode:** a button on each page changes the mode. A status has a word and a colour.
- **For scripts:** `/api/<page>` gives the JSON of each page. `/metrics.json`, `/progress.json` and `/health` stay.
- **Unreadable database:** `/` answers 200 and shows the error. The `/api/<page>` replies that read the database and `/health` answer 503. `/api/run/<id>` answers 404 for an unknown run.
- **Stack:** the Python standard library serves JSON and the built files. The pages are a Svelte app in `dashboard-ui/` ([ADR 0016](adr/0016-dashboard-as-a-local-app.md)). To run it needs no Node.

## Metrics

- **Store:** every run goes to a local SQLite database, default `<out_dir>/ocr-reader.db` (`run_db`). Disable with `record_runs = false`.
- **Tables:** `runs` (one row per run), `pages`, `events`, `services` (last self-check of each container server).
- **WAL:** the store runs in WAL mode, so the dashboard reads while a parse writes.
- **North star:** `straight_through` = `data_verified` and `bank_known`. View `v_kpi.straight_through_rate`.
- **Halves:** `v_kpi.data_verified_rate` and `v_kpi.bank_known_rate`, so an unknown bank never hides good data.
- **Views:** `v_kpi`, `v_daily`, `v_input_mix`, `v_recipe_methods`, `v_recipes`, `v_banks`, `v_errors`, `v_models`, `v_model_calls`, `v_interfaces`.
- **Guardrails:** accuracy against ground truth, gate failures, `review_reasons`, parse errors, p50 and p95 job time, failures by `error_code`.

## Logs

- **File:** `events.jsonl`, default `<out_dir>/events.jsonl` (`events_file`). One JSON object per event.
- **Python logging:** logger `ocr_reader`. It is silent until your app configures it.
- **JSON lines:** `configure_json_logging(path=None, level=INFO, redact=True)` writes to a file or stdout.
- **Correlation:** every job line has `run_id` and `trace_id`. The job makes a `trace_id` when the caller sends none. Lines of no job have `None`.
- **Redaction:** on by default. Payee, counterparty, description and text values become `sha256:<12 hex>`. It also masks IBANs, card numbers and account numbers in other strings.
- **Content:** ids, stages, timings and counts. It adds file name, bank, error text and the traceback of an unexpected error. The same redaction applies to all of them. The container log keeps less: see [container.md](container.md).
- **Progress events:** `stage.started`, `page.started` (`page`, `pages_done`, `pages_total`), `page.reread`. A job that raises ends with `job.aborted`.
- **Model calls:** one `model.call` per call with `role`, `model`, `page`, `tokens_in`, `tokens_out`, `seconds` and `outcome`. Failed calls count. `seconds` includes the wait for the model.
  - In three cases, ocr-reader logs a call but does not count it. The call did not reach the model (`model_unavailable`). The model server failed the trust check (`untrusted_server`), or the model does not run on this computer (`configuration`). The job ended first (`cancelled`, `timeout`).
- **Model totals:** `metadata.models` and the `runs` table hold calls, tokens and seconds. A log reset of scope `events` keeps them.
- **Reset:** `DELETE /v1/logs` of the API. See [interfaces.md](interfaces.md).
- **Questions:** the `ocr-debug` skill runs the queries of `adapters/telemetry/insights.py`.

## See also

- **Interfaces:** [interfaces.md](interfaces.md).
- **Error codes:** [errors.md](errors.md).
- **Models and configuration:** [models.md](models.md).
- **Security:** [security.md](security.md).
