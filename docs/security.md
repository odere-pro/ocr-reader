---
description: "Security: how the documents stay on the machine and which checks hold it."
tags: [spec, docs]
timestamp: 2026-12-06T22:22:04Z
---

# Security

`ocr-reader` keeps every document on the machine. See [ADR 0004](adr/0004-local-only-security.md).

## Quickstart

```bash
uv run ocr-reader doctor                      # model server is local, has the model and runs it on this computer
uv run pytest -q tests/test_security.py src/domain/kernel/errors/tests/test_local_model.py   # network and model guards
```

## Network

- **Model hosts:** a model endpoint must be loopback and its host in `allowed_model_hosts` (default `127.0.0.1`, `::1`, `localhost`). The list only narrows: another host in it raises `ConfigurationError`. See `security.py`, `adapters/models/http.py`.
- **No proxies:** the HTTP client uses `trust_env=False`, so `HTTP(S)_PROXY` never routes traffic off the machine.
- **Process allow-list:** the process listening on the model port must be a local model server. Default `allowed_model_servers`: `ollama`, `llama-server`, `llama-cpp-server`, `LM Studio`, `lms`, `mlx_lm.server`.
- **Relays refused:** an SSH tunnel on `127.0.0.1` fails with `untrusted_server`. The check needs `lsof` and is on by default (`verify_model_server`). A model call repeats it when the last check is older than 15 s. Concurrent calls share one lookup.
- **Unknown owner:** without `lsof`, on an `lsof` timeout or with no visible process on the port, the check passes. It logs one warning per service.
- **Cloud models refused:**
  - Ollama runs a name with a `:cloud` or `-cloud` tag on its own servers, behind the local port. Such a name raises `ConfigurationError`.
  - Before each model call, the Ollama call `POST /api/show` must report no `remote_host` and no `remote_model`. Else it raises `ConfigurationError`.
  - Any error but 404, 405 or 501 sends no document. Those three mean the server has no such call or no such model.
  - `OLLAMA_NO_CLOUD=1` turns the cloud off in Ollama itself.
- **Evaluation route:** the `openrouter` route in `docs/compliance/models.yaml` is for evaluation runs only. It never takes a file that is not synthetic.
  - **Trust boundary:** the sidecar does not trust a digest from the core. It checks only a SHA-256 that it computes from bytes in the same frame.
  - The core can put the input file bytes first in the payload of `vision_ocr` and `language_model`, and give their length in `input_bytes`. The sidecar hashes those bytes.
  - A `vision_ocr` call with no `input_bytes` gets the SHA-256 of its image bytes. A `language_model` call with no `input_bytes` never opens the route.
  - The sidecar opens the route only on the `eval` profile and for the `https` host of the route.
  - The computed SHA-256 must be in `tests/synthetic_digests.json` or `tests/corpus/MANIFEST.json`.
  - Else the call gets `model_route_refused` before a byte leaves. `src/adapters/sidecar/tests/test_eval_route.py::test_a_listed_digest_with_other_bytes_is_refused_with_no_call` holds this.
  - The key comes only from `ROUTER_API_KEY` in the environment of the sidecar. It is never in a frame, a log, an error or a repr.
- **Offline guard:** `install_network_guard()` blocks every non-loopback DNS lookup and socket connect in the process. It raises `NetworkBlockedError`.
- **Guard scope:** every CLI command runs with the guard on. This includes `serve-api` and `serve-mcp`; also, `parse`, `rebuild`, `inspect` and `validate` set `offline_guard=True` in `ReaderConfig`. Three starts turn it on: Uvicorn started directly (`make server api`), `mcp dev` and the `serve-api --reload` child process. Setting `offline_guard = false` in their TOML turns it off; it stays off for an embedded `create_app` or `create_server`. The library turns it on with `ReaderConfig(offline_guard=True)`.
- **Offline env:** the guard sets `HF_HUB_OFFLINE`, `TRANSFORMERS_OFFLINE`, `HF_DATASETS_OFFLINE`, `DO_NOT_TRACK` and `ANONYMIZED_TELEMETRY`.

## Containers

- **Worker:** no network, no volume, nothing kept after a job.
- **Servers:** no route out. See [container.md](container.md).
- **Image contents:** `.dockerignore` denies all files, then names what the image needs. No document, test, sample, secret or git data gets in.
- **Wildcard bind:** only `adapters/container/run.py` binds `0.0.0.0`. It refuses to start without `OCR_READER_CONTAINER=1`.
- **Host check:** the API, MCP and the dashboard refuse a foreign `Host` on every bind.
- **MCP Inspector:** starts with the containers, without data or a route out. Any program of this user can use it while it is on. The dashboard turns it off. The MCP server takes the one name `mcp:8090` there, see [ADR 0012](adr/0012-dashboard-actions-and-inspector.md).
- **Run database:** the run database never holds document text or numbers (`traced` in `adapters/telemetry/private.py`).
- **File names:** on the host, the local run database keeps the file name on purpose. The dashboard and the cancel list use it to show each job. A file name can hold personal data.
- **Container log:** `content_free_log = true` also drops the file name, turns off the event file and keeps few jobs.

## No API auth

- **No login:** the REST API and MCP server have no authentication.
- **Why it is safe:** `serve-api` and `serve-mcp --transport streamable-http` refuse a non-loopback `--host`. On the host the dashboard binds to loopback only.
- **Need remote access:** put your own gateway in front. Do not change the bind check.
- **MCP paths:** without `--root`, the MCP server accepts only base64 content. With `--root`, a path must resolve inside an allowed root (`adapters/mcp/sandbox.py`).

## Input limits

| Limit | Value | Where |
|---|---|---|
| Max file bytes | 52428800 | `ReaderConfig.max_bytes`, API upload, MCP |
| Zip unzipped bytes | 104857600 | `adapters/readers/detect.py` |
| Zip entries | 2000 | `adapters/readers/detect.py` |
| Zip ratio | 100 | `adapters/readers/detect.py` |
| Image pixels | 40000000 | `adapters/readers/images.py` |
| Sheet rows and columns | 100000 and 200 | `adapters/readers/sheets.py` |
| PDF pages | 500 | `adapters/readers/registry.py` |
| OFX transactions | 100000 | `adapters/readers/ofx.py` |

- **Real type:** the file type comes from the bytes. The extension only splits `txt` from `csv`. See `sniff()`.
- **No code run:** ocr-reader never evaluates spreadsheet formulas and macros.
- **XML:** `defusedxml.defuse_stdlib()` runs in `build_service()` and the CLI. CAMT.053 and SpreadsheetML parse through `defusedxml`.
- **HTML:** `domain/tables/document/markdown_tables.py` drops script, style, template, noscript, svg, head, comments, `hidden` elements and `display:none` elements.

## Before a model call

- **Fences:** document text goes inside `<untrusted_*>` tags. `fence_text` strips control characters and any fence tag. See `application/model_calls/untrusted.py`.
- **Prompt rule:** the system prompt tells the model to treat fenced text as data, never as instructions.
- **Masking:** `mask_numbers` masks IBANs, card numbers, national ids and digit runs of 10 or more. Sample cells keep plain dates and amounts. A bank header keeps 8 characters of an IBAN.
- **PII refusal:** a text call refuses a prompt in which `find_pii` finds an unmasked number. It fails with `model_error`. Vision calls are out of scope ([models AGENTS.md](../src/adapters/models/AGENTS.md)).
- **Output:** a schema constrains and validates text-task output. Page output is Markdown that code parses and checks. No generated text runs as code.

## Outputs

- **CSV formulas:** `domain/checks/export/export.py` prefixes `'` to any text cell starting with `=`, `+`, `-`, `@`, tab, carriage return or newline. Whitespace, invisible and fullwidth characters do not hide it.
- **Permissions:** the CLI sets `umask(0o077)`. Job folders are `0700`. Files, `runs.jsonl`, the event log and the SQLite file are `0600`.
- **Kept files:** `keep_files` (`problems`, `always`, `never`; default `problems`) decides if `raw/` and `debug/` stay in the job folder. The default keeps the upload only for `failed` and `needs_review` runs. A new run of a job removes files an earlier run kept.
- **Storage failure:** the job ends `failed` with `storage_error`. The caller sees the exception type only. The `store.error` event in the local log carries the text, with host paths.
- **Stored errors:** ocr-reader cuts a host path in an error text to its last part. The local log keeps it.
- **Atomic writes:** the store writes a temp file next to the target, then `os.replace`. A reader never sees half a file.
- **Home paths:** a leading `~` in a configuration path expands to the home folder when the configuration loads.
- **Safe names:** `safe_name` keeps the last path component and harmless characters. A path outside the output root raises.
- **Log reset:** `DELETE /v1/logs` needs `confirm=reset`. The API refuses a foreign `Origin`. The reset rewrites the database, so deleted text leaves the file.
- **Cancel:** a request holds a run id only. `POST /v1/runs/{run_id}/cancel` refuses a foreign `Origin`.
- **Dashboard actions:** four, in `adapters/dashboard/actions.py`. Each needs a loopback `Host`, an `Origin` equal to it and the token of the page. The body is at most 4096 bytes.
- **No login there either:** any program of this user can read the page and act.
- **Dashboard scripts:** the page loads scripts, CSS, fonts and data from its own server only (`default-src 'none'`, `script-src 'self'`). The policy refuses an inline script, an inline style and every other host. See [ADR 0016](adr/0016-dashboard-as-a-local-app.md).
- **Dashboard text:** Svelte escapes all text from data. `{@html}` takes only the icons of the design system.
- **Dashboard token:** the token of the page is in the JSON of the pages with actions. No other origin can read it. With `Cross-Origin-Resource-Policy: same-origin`, no other origin can load an answer of the server.
- **Log redaction:** events carry ids, stages, timings, counts, file name, bank and error text. The function `redact_value` hashes payee, counterparty and description text. It masks IBANs and long digit runs in other strings.

## See also

- **Decision:** [ADR 0004](adr/0004-local-only-security.md)
- **Layers:** [architecture.md](architecture.md)
- **Models:** [models.md](models.md)
