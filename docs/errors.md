---
description: "Error codes: each stable code, its meaning and its exit code."
tags: [spec, docs]
timestamp: 2026-12-06T22:22:04Z
---

# Error codes

Every error has a stable code in `Code` (`src/domain/kernel/errors/codes.py`). `ERROR_SPECS` (`src/domain/kernel/errors/errors.py`) holds the hint and retry advice of each code. Each entry point maps the code in its own table: `EXIT_CODES` (`src/adapters/cli/exits.py`) and `HTTP_STATUS` (`src/adapters/api/status.py`) ([ADR 0005](adr/0005-output-contract-and-errors.md)).

## Quickstart

```bash
curl -i -F file=@empty.pdf http://127.0.0.1:8000/v1/statements/parse
uv run python .claude/skills/ocr-facts/scripts/facts.py --section errors
```

- **Rule:** document problems return `status` `failed` with a stable `error_code`. Only a misconfiguration or a wrong option raises.
- **Needs review:** `needs_review` is not an error. It returns output with `quality.review_reasons`.

## Code table

| Code | Meaning | CLI exit | HTTP | Retryable | Retry-After |
|---|---|---|---|---|---|
| `empty_file` | The file has 0 bytes. | 3 | 400 | no | - |
| `file_too_large` | Over `max_bytes` (50 MiB), 500 PDF pages or image frames, or 100000 OFX transactions. | 3 | 413 | no | - |
| `unsupported_file` | Unknown or unsupported file type. | 3 | 415 | no | - |
| `encrypted_file` | Password-protected PDF. | 3 | 422 | no | - |
| `no_table_found` | No transaction table in the file, or no recipe for its columns. | 4 | 422 | no | - |
| `mapping_failed` | `validate`: the CSV columns could not be mapped. | 4 | 422 | no | - |
| `ocr_failed` | Pages could not be read. | 4 | 422 | no | - |
| `model_unavailable` | Local model server is unreachable. | 5 | 503 | yes | 5 s |
| `untrusted_server` | The model port is served by an unknown process. | 5 | 503 | no | - |
| `model_error` | The model answered with something unusable. | 5 | 502 | yes | - |
| `timeout` | The job hit `timeout_s`, or the MCP default of 3600 s. | 124 | 504 | yes | - |
| `cancelled` | The caller cancelled the job. | 130 | 499 | no | - |
| `invalid_request` | Bad arguments, ids or body. | 64 | 400 | no | - |
| `storage_error` | Results could not be stored. | 1 | 500 | yes | - |
| `configuration` | The service is misconfigured, or the model does not run on this computer. | 78 | 500 | no | - |
| `protocol_mismatch` | A frame has no version or a version that this side does not speak. | 78 | 500 | no | - |
| `model_route_refused` | The model route is closed: an app route off loopback, or an eval route outside the eval profile or for a file off the list. | 78 | 500 | no | - |
| `model_key_missing` | The model route names a key variable, and the key is not set. | 78 | 500 | no | - |
| `model_not_evaluated` | The digest of the installed Ollama model is not the digest of its eval record, or the record is `null`. The model is not called. | 78 | 500 | no | - |
| `internal` | Unexpected error. Unknown codes count as `internal`. | 1 | 500 | no | - |

- **Archives:** zip entry, size and ratio limits raise `unsupported_file`, not `file_too_large`.
- **Hints:** each code has a `hint` string in `ERROR_SPECS`. API and MCP bodies carry it.
- **Not found:** an unknown job or run returns code `not_found`. It is not a `Code`: HTTP 404 on the API, an error object over MCP.

## Fault groups

Each code is in exactly one group of `FAULT_GROUPS` (`src/domain/kernel/errors/codes.py`).

| Group | Codes | Cause |
|---|---|---|
| `input` | `empty_file`, `file_too_large`, `unsupported_file`, `encrypted_file`, `invalid_request` | The caller sent a bad file or bad arguments. |
| `content` | `no_table_found`, `mapping_failed`, `ocr_failed` | The file is valid, but its data could not be read. |
| `model` | `model_unavailable`, `untrusted_server`, `model_error` | The local model server failed. |
| `job` | `timeout`, `cancelled` | The job stopped before its end. |
| `storage` | `storage_error` | The results could not be stored. |
| `config` | `configuration`, `protocol_mismatch`, `model_route_refused`, `model_key_missing`, `model_not_evaluated` | The service is misconfigured. |
| `internal` | `internal` | An unexpected error. |

## REST error body

```json
{"error": {"code": "empty_file", "message": "...", "hint": "...", "retryable": false}}
```

- **Status:** taken from `HTTP_STATUS`. The API sets `Retry-After` when the spec has a `retry_after_s` value.
- **Failed parse:** a run that ends `failed` returns the `ProcessMetadata` plus a `problem` object with the same four fields.
- **No detail:** `internal`, `storage_error` and `untrusted_server` runs carry the message "The run failed." on REST and MCP.
- **Validation errors:** a bad request returns `invalid_request` with the field name in `message`.
- **Unexpected errors:** `internal` with no details. The trace goes to the server log.
- **Other HTTP errors:** code `http_error`, for example 405 on a wrong method. An unknown path is `not_found`.
- **Wrong `Host`:** 421 with `{"error": "host not allowed"}`.
- **Client hang-up:** `cancelled` stops the job at its next checkpoint. The response is 499.

## MCP error result

```json
{"code": "model_unavailable", "message": "...", "hint": "...", "retryable": true, "run_id": "...", "job_id": "..."}
```

- **Shape:** the tool result has `isError` set. `structuredContent` holds the object.
- **Fields:** `code`, `message`, `hint`, `retryable`. A failed `parse_statement` adds `run_id` and `job_id`.
- **Unexpected errors:** `internal` with the message "Unexpected error."

## Library and CLI

- **Library:** `parse_statement` returns a `ParseResult`. Read `metadata.status`, `metadata.error_code` and `metadata.error`.
- **Raises:** `ConfigurationError`, also for a model that does not run on this computer. Pydantic's `ValidationError` for another wrong option. Subclasses of `OcrReaderError` carry the `code`.
- **CLI:** `parse` shows `failed (<code>)` in the status column. Exit codes: [cli.md](cli.md).

## See also

- **CLI exit codes:** [cli.md](cli.md).
- **Interfaces:** [interfaces.md](interfaces.md).
- **Decision:** [ADR 0005](adr/0005-output-contract-and-errors.md).
