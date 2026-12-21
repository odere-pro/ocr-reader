---
description: "Interfaces: the library, the REST API and the MCP server with one contract."
tags: [spec, docs]
timestamp: 2026-12-06T22:22:04Z
---

# Interfaces: library, REST API, MCP server

All interfaces call the same service and return the same `3.1` contract ([ADR 0006](adr/0006-one-service-three-interfaces.md)).

## Quickstart

```bash
uv run ocr-reader serve-api --host 127.0.0.1 --port 8000
curl -F file=@statement.pdf http://127.0.0.1:8000/v1/statements/parse
uv run mcp dev src/adapters/mcp/server.py
```

- **Extras:** the API needs `uv sync --extra api`. The MCP server needs `uv sync --extra mcp`.
- **CLI:** see [cli.md](cli.md). Error codes: see [errors.md](errors.md).

## Python library

```python
from ocr_reader import ParseOptions, ParseRequest, build_service, parse_statement

result = parse_statement("statement.pdf", wide=True)
with build_service(config) as service:
    result = service.parse(ParseRequest(data=raw, filename="a.pdf", options=ParseOptions(pages="1-3")))
```

- **`parse_statement(source, *, filename, config, **options)`:** takes a path or bytes. Options are `ParseOptions` fields. It reuses one service per configuration and closes it at exit.
- **`build_service(config, ...)`:** custom wiring (store, telemetry, fakes). Use it as a context manager to close it at a known point.
- **`ParseRequest`:** `path` or `data`, `filename`, `options`, `interface`, `trace_id`.
- **`ParseOptions`:** `model`, `dialects`, `wide`, `expected_csv_text`, `pages`, `day_first`, `default_currency`, `use_agents`, `learn_recipes`, `timeout_s`, `keep_debug`, `force_ocr`, `use_cache`.
- **`ParseResult`:** `job_id`, `report`, `metadata`, `csv`, `artifacts`, and the read-only field `ok`.
- **Artifacts:** `parsed.csv`, `report.json` and `metadata.json`. Also `parsed_wide.csv` with `wide`. Also `<dialect>.csv` per dialect. Also `raw/<file>` as `keep_files` says. Also `debug/*`, if `keep_debug` is on or the run failed.
- **Stable ids:** `transaction_id` is a hash of account, date, amount, description and occurrence, so a re-import de-duplicates.
- **Dialects:** `dialects=['handelsbanken']` writes `handelsbanken.csv` with `Reskontradatum;Transaktionsdatum;Text;Belopp;Saldo;Meddelande`. Several accounts give `handelsbanken-1.csv`, `handelsbanken-2.csv`.
- **Progress:** `service.parse(request, progress=fn, cancel=token)` calls `fn(stage, fraction)` at the start of each stage, after each page and at the end. The CLI spinner and the dashboard show it. REST and MCP replies come at the end only.
- **Run time:** a file takes milliseconds (spreadsheet, CSV, digital PDF with a known recipe) to minutes (scanned PDF, see [models.md](models.md)). Call parse from a background worker.
- **Failures:** document problems return `status` `failed` with an `error_code`. A misconfiguration or a model that does not run on this computer raises `ConfigurationError`. Another wrong option raises pydantic's `ValidationError`.
- **Control:** `CancelToken` and `timeout_s` stop long jobs, also while they wait for the model. The service closes a model call that it already sent. MCP `parse_statement` without `timeout_s` stops after 3600 s.

## REST API

Start: `uv run ocr-reader serve-api` (port 8000, bind `127.0.0.1` or `::1` only). The API has no authentication.

| Route | Purpose |
|---|---|
| `POST /v1/statements/inspect` | File type, bank and header check. No model call. |
| `POST /v1/statements/parse` | Parse an uploaded file into report, metadata and CSV. |
| `POST /v1/statements/validate` | Balance, date and schema checks on CSV or transactions. |
| `GET /v1/jobs/{job_id}/transactions` | Paged rows of a stored job (`offset`, `limit`; default 100, 1 to 1000). |
| `GET /v1/runs/active` | Jobs in progress of every process on this run database. |
| `POST /v1/runs/{run_id}/cancel` | Ask a running job to stop. 202, or 404 when it is not in progress. |
| `GET /v1/runs/{run_id}` | `ProcessMetadata` of a stored run, without host paths. |
| `POST /v1/runs` | Store the metadata of a run of the worker or the CLI. 201, or 200 when the run is known. |
| `DELETE /v1/logs` | Reset the logs (`confirm=reset`, `scope`). |
| `GET /health/live` | Process liveness. Always `{"status": "ok"}`. |
| `GET /health/ready` | 200 when the run DB and the model server answer, else 503. With `provider = "none"` only the run DB counts. |

- **Upload:** multipart field `file`, one file. Limit 50 MiB (`max_bytes`). Larger bodies get 413 `file_too_large`.
- **Parse form fields:** `dialects`, `wide`, `use_agents`, `pages`, `timeout_s`, `day_first`, `default_currency`, `force_ocr`, `use_cache`.
- **CSV response:** send `Accept: text/csv` to `parse` for plain CSV. Headers: `X-OCR-Reader-Run-Id`, `X-OCR-Reader-Straight-Through`.
- **Cancel:** the job looks every 0.5 s, also while the model answers, and ends `failed` with `cancelled`. It works for each API, MCP and CLI job on the same run database. It does not work for the worker. 403 for a page of another host.
- **Reset scope:** `events` (default) deletes the event log and empties `events.jsonl`. `all` also deletes runs and pages and empties `runs.jsonl`.
- **Reset keeps:** job folders, recipes, service health and server log files. It also keeps the events of jobs heard of in the last 660 s.
- **Reset response:** `scope`, `events`, `runs`, `pages`, `wiped`. `wiped` is `false` when a reader kept old bytes in the database file.
- **Reset refusals:** 400 without `confirm=reset`, 403 for a page of another host. The API deletes nothing.
- **JSON response:** `job_id`, `run_id`, `status`, `report`, `metadata`, `csv`.
- **No host paths:** the MCP rules below hold for REST errors and metadata too.
- **Validate body:** JSON `{"csv": "..."}`, `{"transactions": [...]}` or a bare array, plus `default_currency`. Or the CSV as `text/csv`. The API checks rows of several accounts per account.
- **Tracing:** `X-Request-ID` or `traceparent` becomes the run's `trace_id`.
- **Concurrency:** 4 service calls at once. Health checks are exempt.
- **Docs:** `/docs` is Swagger UI from the package (`adapters/api/swagger/`). It loads nothing from another host. `/openapi.json` is the schema.
- **Errors:** status and body shape are in [errors.md](errors.md).

## MCP server

Dev inspector: `uv run mcp dev src/adapters/mcp/server.py` (same as `make server mcp`). In Docker one starts with the other servers, see [container.md](container.md).

- **stdio:** `uv run ocr-reader serve-mcp --transport stdio` for local agents.
- **streamable-http:** `uv run ocr-reader serve-mcp --transport streamable-http --port 8090`. Endpoint `/mcp`, loopback only.
- **Sandbox:** `file_path` inputs read only under `allowed_roots`. Set them with `--root` (repeatable) for `serve-mcp`, or `OCR_READER_MCP_ROOTS` (`os.pathsep`-separated) for `mcp dev`.
- **No roots:** the server refuses `file_path`. Send `content_base64`.
- **Configuration:** `serve-mcp` reads only `--config`. `mcp dev` reads `OCR_READER_CONFIG`. Run as a script, the module reads `OCR_READER_MCP_TRANSPORT` too. Size limit is `max_bytes` (50 MiB). 4 jobs at once.

| Tool | Key parameters | Purpose |
|---|---|---|
| `inspect_statement` | `file_path` or `content_base64`, `filename` | Format and bank check. No model call. |
| `parse_statement` | same, plus `preview_rows`, `use_agents`, `pages`, `day_first`, `default_currency`, `timeout_s`, `use_cache` | Run the pipeline. Returns totals, ids, balance check and a row preview. |
| `get_statement_transactions` | `job_id`, `offset`, `limit`, `min_amount`, `max_amount`, `search_text`, `needs_review_only` | Paged and filtered rows. |
| `validate_statement_csv` | `csv_text`, `default_currency` | Deterministic CSV checks. |

- **Limits:** `preview_rows` default 20, max 100. `limit` default 100, max 200.
- **Option checks:** REST, MCP and CLI refuse a `default_currency` outside `^[A-Z]{3}$` and a `timeout_s` of 0 or less (`invalid_request`).
- **No learning option:** a tool call never sets `learn_recipes`.
- **Exactly one source:** give `file_path` or `content_base64`, never both.
- **No host paths:** `artifacts` lists names. `internal`, `storage_error` and `untrusted_server` give no detail. Metadata names the model server program only.
- **Errors:** a failed call returns `isError` with `{code, message, hint, retryable}`. A failed parse adds `run_id` and `job_id`.

| Resource | Content |
|---|---|
| `ocr-reader://banks` | Registered banks from the TOML registry. |
| `ocr-reader://models` | Model routes from `docs/compliance/models.yaml`: name, route, use, host name, model id and `digest_set`. No key and no full URL. |
| `ocr-reader://recipes` | Recipe id, origin, bank, kind and columns. Labels are untrusted, masked and capped. No samples or folders. |
| `ocr-reader://runs/recent` | Last 20 runs and their straight-through rate. |
| `ocr-reader://runs/{run_id}/metadata` | Full metadata of one run. |
| `ocr-reader://jobs/{job_id}/metadata` | Metadata of the latest run of a job. |

## Report schema

- **Columns, values and status:** see the Output Schema in [README.md](../README.md#output-schema) and [errors.md](errors.md) for `failed`.
- **For host apps:** `bank.key`, `layout_id`, `source_columns`, `file_type`, `pending_rows`; per row `raw`, `description_raw`, `bank_reference`. See [budget-buddy.md](budget-buddy.md).
- **Accounts:** `accounts` has one record per account and currency, in file order. `account_index` of a row points into it.
- **Several accounts:** `account` is empty and the balances are null; `currency` is the common one. The field `metadata.quality.accounts` holds the gates of each, without details. The file's own gates hold the details and can quote a bad line. Ids come from the account and currency, so they equal those of the same statement in its own file. Two limits, both counted on: a file that is not split, and equal rows in two statements of one account.
- **Amounts and currency:** amounts are exact, with at least two decimals. A currency is three capital letters or null.
- **Worker:** a host process can parse over stdio. See [container.md](container.md).
- **JSON Schemas:** `report_json_schema()` and `metadata_json_schema()`. Version `SCHEMA_VERSION` is `3.1`.

## See also

- **CLI:** [cli.md](cli.md)
- **Error codes:** [errors.md](errors.md)
- **Containers:** [container.md](container.md)
