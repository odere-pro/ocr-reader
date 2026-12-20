---
description: "Configuration reference: each key of ocr-reader.toml and its default."
tags: [spec, docs]
timestamp: 2026-12-12T01:42:42Z
---

# Configuration: `ocr-reader.toml`

Every key is optional. A key you leave out keeps its default. The keys and defaults are in `ReaderConfig` in `src/wiring.py`.

## Quickstart

```bash
cp ocr-reader.toml.example ocr-reader.toml
uv run ocr-reader parse -c ocr-reader.toml FILE
```

## Preset

| Key | Default | Use |
|---|---|---|
| `preset` | `"m1-32gb"` | The only preset (MacBook Pro M1, 32 GB). It changes no default today. |

## Model server

The model server must run on this machine.

| Key | Default | Use |
|---|---|---|
| `provider` | `"ollama"` | `"ollama"`, `"openai"` (LM Studio, llama.cpp server) or `"none"`. With `"none"`, scans fail. |
| `base_url` | set by `provider` | `"ollama"` uses `http://127.0.0.1:11434`. `"openai"` uses `http://127.0.0.1:1234`. |
| `model` | `"qwen3.5:latest"` | The one model. It reads images, names banks and drafts recipes. A cloud tag is refused. |
| `num_ctx` | `8192` | The context window in tokens. |
| `keep_alive` | `"5m"` | How long Ollama keeps the model loaded. |
| `think` | `false` | Ollama only. TOML cannot set "let the server decide" (`None`). A model that refuses `think` fails the call: set `false` for that model. The client never sends the call again without `think`. |
| `verify_model_server` | `true` | Check that the process on the port is a known local server. |
| `offline_guard` | `false` | `true` blocks every non-loopback socket in the process. A server started from the environment turns it on unless the file sets it. The CLI is always guarded. |
| `model_digests` | read from `docs/compliance/models.yaml` | The Ollama model name and the digest of its eval run. A model with no match is not called: `model_not_evaluated`. |
| `allowed_model_servers` | `["ollama", "llama-server", "llama-cpp-server", "LM Studio", "lms", "mlx_lm.server"]` | The server names that `verify_model_server` accepts. |
| `sidecar_socket` | not set | The Unix socket of the sidecar. When it is set, model calls, events and runs go to the sidecar, and the process makes no model client and no runs database. The API, MCP and container entry points read `OCR_SIDECAR_SOCKET` and it replaces the file value. A missing sidecar or another protocol version stops the start: `model_unavailable` or `protocol_mismatch`. |

## Storage and run metadata

| Key | Default | Use |
|---|---|---|
| `out_dir` | `"out"` | Job folders, the runs database and the events log. `parse`, `inspect`, `validate` and `rebuild` use `--out` instead. |
| `recipes_dir` | `"~/.ocr-reader/recipes"` | Learned recipes: TOML files and their regression samples. |
| `record_runs` | `true` | Write each run to the SQLite runs database. |
| `run_db` | file `ocr-reader.db` in `out_dir` | The runs database. |
| `events_file` | file `events.jsonl` in `out_dir` | The events log. |
| `content_free_log` | `false` | `true` drops file names, turns off the event file and keeps few jobs. The containers set it. The runs database never holds document text. |
| `extra_bank_registries` | `[]` | More bank registry TOML files. |
| `keep_files` | `"problems"` | Keep the raw upload and the debug files of failed and `needs_review` runs. The other values are `"always"` and `"never"`. |
| `learn_recipes` | `true` | Save a recipe that the model drafted and the gates passed. |

## Limits

| Key | Default | Use |
|---|---|---|
| `max_bytes` | `52428800` | The largest input file: 50 MiB. |
| `max_tokens` | `4096` | The largest answer of an image call in tokens. Text calls use 2048. |
| `model_timeout_s` | `600.0` | The read timeout of an image call. |
| `text_timeout_s` | `45.0` | The read timeout of a text call. |
| `max_concurrent_model_calls` | `1` | Model calls at one time, for the whole process. |
| `allowed_model_hosts` | `["127.0.0.1", "::1", "localhost"]` | Loopback hosts only. |
| `dpi` | `200` | The render DPI of scanned PDF pages. |
| `retry_dpi` | `300` | The render DPI of the one re-read of a failed page. |
| `ocr_retries` | `true` | Read a failed page one more time. |
| `max_image_side` | `2000` | The longest side of a page image in pixels. |
| `min_text_chars` | `100` | A PDF page with fewer characters counts as a scan. |
| `max_recipe_revisions` | `2` | The recipe drafts that the model can revise after a gate failure. |

## Bank registry keys

`src/adapters/banks/registry.toml` and each file in `extra_bank_registries` hold `[[bank]]` blocks. The identifiers are public and best effort.

| Key | Use |
|---|---|
| `name` | The bank name in the report. A later block with the same name replaces it. |
| `key` | The stable ID for host apps. If it is not set, it comes from `name`. Do not rename one. |
| `country` | The ISO country code. An IBAN must start with it to match `iban_codes`. |
| `currency` | The currency for rows that name none, when the file states no account currency. |
| `names` | How the bank name appears in documents. |
| `bic` | SWIFT/BIC codes. The first 8 characters must match. |
| `iban_codes` | The bank-code part of the IBAN. For SE, characters 5 to 7. |
| `clearing` | Swedish clearing-number ranges, as `[from, to]`. |
| `day_first` | Dates of this bank put the day first. The default is `true`. |
| `has_bare_account` | The account number stands with no label, first on a line above the header. |
| `headers` | Known CSV and Excel export headers. Case and punctuation do not count. |
