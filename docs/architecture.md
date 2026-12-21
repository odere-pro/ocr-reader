---
description: "Architecture: the ports and adapters, the core and the call path of one parse."
tags: [design, docs]
timestamp: 2026-12-06T22:22:04Z
---

# Architecture

`ocr-reader` is hexagonal (ports and adapters). It has a pure core, shared by the library, CLI, REST API, MCP server and stdio worker. See [ADR 0002](adr/0002-ports-and-adapters.md). The diagrams are in [system-design.md](system-design.md).

## Quickstart

```bash
uv run pytest -q tests/test_architecture.py   # the layer rules below
make test all                                     # the whole suite
```

## Layer Rules

```text
Driving adapters   cli, api, mcp, worker, container, dashboard
        │
        ▼
application/       ParseStatementService, stages, ports/ (Protocols)
        │
        ▼
domain/            pure: dates, amounts, mapping, normalise, gates, recipe engine, CSV export
        ▲
        │
Driven adapters    readers, models, recipes, banks, store, telemetry
```

- **domain/:** imports nothing from `application`, `adapters` or `wiring`. It never imports the infrastructure libraries in `INFRASTRUCTURE` (`tests/test_architecture.py`): `httpx`, `pypdfium2`, `pdfplumber`, `openpyxl`, `sqlite3`, `fastapi`, `mcp`, `uvicorn`, `python_calamine`.
- **domain/ has no I/O:** no `open()`, `print()`, `input()`, `.read_text()`, `.write_text()`, `.read_bytes()` or `.write_bytes()`.
- **application/:** imports nothing from `adapters` or `wiring`, and none of those libraries. It reaches the outside through the Protocols in `application/ports/` (`inbound.py`, `outbound.py`, `clock.py`). The cli, api, mcp and dashboard import only `application.ports`. It reads a file only when the caller passes a path.
- **wiring.py:** the composition root, the only place that builds `ParseStatementService` (`build_service()`, `build_worker_service()`). `drift.py` of the `ocr-develop` skill checks it.
- **cli, api, mcp, worker:** never import each other at module level. And `api`, `mcp` and `worker` never import a sibling at all.
- **container:** `run.py` starts `api`, `mcp` and `dashboard`, each inside a function. `cli`, `mcp`, `dashboard` and `container` share `telemetry`.
- **cli:** can import another interface only inside a function body. `serve-mcp` does this so the `mcp` extra stays optional.
- **No tooling in the wheel:** the package ships no benchmark or fixture code and no `cli.py`. The CLI lives in `adapters/cli/`.
- **Enforced by:** `tests/test_architecture.py` (`make test all`) checks the layer, interface and packaging rules. `container` and `dashboard` are outside it.
- **Why one core:** every interface calls the same service. See [ADR 0006](adr/0006-one-service-three-interfaces.md).

## The Pipeline

`ParseStatementService.parse()` in `application/pipeline/pipeline.py` runs these stages in order. The read, extract and transform stages get a timing in `metadata.timings.stages`. `stage.started` and `page.started` events tell the progress (`adapters/telemetry/progress.py`).

| # | Stage | What happens | Module |
|---|---|---|---|
| 1 | load, idempotency | Load bytes. Hash input, output options, tool and schema version and model into a key. With `use_cache`, a stored `ok` job with that key, file name and every requested output is returned as is, unless `expected_csv_text` is set | `pipeline.py` (`_load`), `runs.py` (`idempotency_key`, `cached_result`) |
| 2 | `read` | Sniff the real type from bytes. Apply size, zip, page and pixel limits. Read tables or render page images | `stage_extract.py` (`_read`), `adapters/readers/` |
| 3 | `extract` | Pages with a text layer or sheet become tables with no model. Images and scans go to the model | `stage_extract.py` (`_extract`) |
| 4 | `transform` | Detect bank, resolve recipe, normalise, run gates, re-read failing pages once, learn recipe | `stage_transform.py` (`_transform`) |
| 5 | export | Write `parsed.csv`, `report.json`, `metadata.json`, optional wide and dialect CSV. Keep `raw/` and `debug/` as `keep_files` says (default: `failed` and `needs_review` runs) | `stage_export.py` (`_write_outputs`), `domain/checks/export/export.py` |
| 6 | record | Append to `runs.jsonl` and write the run to SQLite. A recorder failure never fails the job. A storage failure ends the job before this stage | `stage_export.py` (`_write_outputs`, `_record`), `adapters/telemetry/` |

- **Deterministic first:** a model runs for scanned pages and images. It also runs for a layout that no recipe or column alias reads cleanly. It re-reads a digital page that fails the balance or date check. It reads every page when `force_ocr` is `true`. See [ADR 0003](adr/0003-deterministic-first.md).
- **One model gate:** model calls in a process run at most `max_concurrent_model_calls` at a time (default 1).
- **Deadline and cancel:** `parse()` activates a job scope (`application/runs/job_scope.py`). A queued call, a retry and a new call stop with `timeout` or `cancelled`. A lock lets one run of a job store its files at a time.
- **Cancel bound:** a sent call stops within about 0.25 s of a cancel or deadline. Its connection closes.
- **Errors:** an `OcrReaderError` becomes `status = failed` with a stable `error_code`. `ConfigurationError` is the only one that raises.
- **Model:** one local model decides nothing alone. See [ADR 0001](adr/0001-model-and-architecture.md) and [models.md](models.md).

## Recipes

A recipe is data (TOML) that turns one file format into the common schema. A fixed engine, `domain/statement/recipe/recipe.py`, runs it. The engine executes no generated code.

- **Holds:** fingerprint (file kind plus header), column to field map, date formats, decimal mark, sign convention, lines to skip, bank.
- **Sign conventions:** `signed`, `debit_credit`, `marker`, `unsigned`.
- **Built-in:** `src/adapters/recipes/builtin/`, one folder per format.
- **Learned:** `~/.ocr-reader/recipes/<id>/` (`recipes_dir`), stored as `recipe.toml` plus `sample.json`. A learned recipe overrides a built-in with the same id.
- **Hand-edit:** you can hand-edit a learned recipe and mark it `origin = "manual"`, a label that `recipes list` shows (`domain/statement/recipe/recipe.py`).
- **Order:** stored recipe, then known column aliases, then a model draft with at most `max_recipe_revisions` (2) revisions. The draft sees the header, the first 6 rows and up to 600 characters above the table, masked. If the draft still fails, the result is `needs_review` with the best partial output. The service saves no recipe.
- **Never drafted:** CAMT.053, OFX and MT940 are structured. They never call a model.
- **Saved only when:** every gate passed. The bank is known with confidence 0.8 or more. At least 3 rows parsed. Never from a bank file. A model recipe also needs a balance chain.
- **Check them:** `ocr-reader recipes test` replays each regression sample with no model.

## Gates

Every result passes the same checks. `domain/checks/gates/gates.py` joins them. A failed gate gives `needs_review` with reasons, never a silent pass.

| Gate | Catches |
|---|---|
| `rows_found`, `no_parse_errors` | mapping mistakes |
| `balance_chain` | misread amounts and balances |
| `opening_plus_sum_is_closing`, `printed_balances`, `rows_left_out` | missing or extra rows; a printed balance the rows contradict; an undated amount (unless pending rows continue the proven chain) or unmapped table (the last two listed only when they fail) |
| `signs_verified`, `skip_patterns` | wrong money direction; a drafted recipe that lost a refused pattern (listed only when it fails) |
| `dates` | misread dates |
| `row_count` | dropped or invented rows against the PDF text layer |
| `all_pages_read`, `page_checks` | reading problems |
| `model_rows_verified` | model-read rows whose amounts no balance chain or printed total confirms |
| `model_text_verified` | rows from a page that the model read with no text layer: no code checks their names and descriptions |
| `multi_account` | several accounts or currencies in one file that the pages do not tell apart without doubt; listed only when it fails. Other bank files are split and every gate is judged per account ([ADR 0011](adr/0011-per-account-results.md)) |
| `statements_distinct` | statements that repeat each other's rows or do not continue each other; listed only when it fails |
| `input_quality`, `ocr_cross_read` | low-resolution pages and disagreeing reads |

- **Date window:** value date within 14 days of the booking date. Booking date inside the printed period plus 3 days.
- **Re-read:** the `transform` stage re-reads a page once when it breaks the balance chain or the date check. It keeps the new read only if that page's problems drop. The balance chain can prove a money cell that the PDF text layer lacks. That cell counts only when it is the single unknown of its links. Dates, references and unproven rows keep the check.
- **Flags:** `quality.data_verified` is every gate passed. `quality.bank_known` is separate, so an unknown bank never hides good data.

## Normalisation

`domain/statement/normalise/normalise.py` and `domain/kernel/values/values.py` decide one date format per date column and one decimal mark for all money columns.

- **Dates:** ISO, `28.09.2026`, `09/28/2026`, month names, short years (`26-09-28`). Day-first or month-first comes from values above 12 and the smallest date span.
- **Amounts:** decimal mark (`1.234,56` or `1,234.56`) and thousands separators (space, NBSP, `.`, `,`, `'`).
- **Signs:** minus (Unicode minus and dashes too), trailing minus, parentheses, `CR/DR`, debit and credit columns, direction column. The balance chain gives the sign of an unsigned amount.
- **Currency:** column, amount text, money column headers ("Saldo SEK"), statement header, bank default, then the `default_currency` option.
- **Lines:** ocr-reader merges wrapped text and drops repeated headers. Subtotal lines are not transactions. Opening and closing balance lines become report fields.

## Bank Detection

Rules come first, from `src/adapters/banks/registry.toml` and `domain/statement/banks/banks.py`.

- **Evidence:** BIC, checksum-validated IBAN bank code, Swedish clearing ranges, bank names in the header, known export headers. A bank name printed in the header overrules column-name evidence. In a bank file only the account's own IBAN and BIC count. An OFX sign-on (`FI`, `ORG`) counts by its exact name. Every statement must point at one bank; two give none.
- **Accepted without a model:** confidence 0.8 or more and a margin of 0.2 over the runner-up.
- **Otherwise:** a stored recipe's bank, if that name is printed in the file. With no stored recipe, ocr-reader asks the model only when the alias recipe is missing or fails a gate. It sees the masked header and gets one revision (`application/model_calls/bank_id.py`). Never for a bank file.
- **Grounded:** the model's answer must appear in the header text or match rule evidence.
- **Add a bank:** add a `[[bank]]` block, or set `extra_bank_registries` in `ReaderConfig`.

## See also

- **Ports:** [ADR 0002](adr/0002-ports-and-adapters.md)
- **Deterministic first:** [ADR 0003](adr/0003-deterministic-first.md)
- **Interfaces:** [ADR 0006](adr/0006-one-service-three-interfaces.md) and [interfaces.md](interfaces.md)
- **Security:** [security.md](security.md)
- **Models:** [models.md](models.md)
