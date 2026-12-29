---
description: "Requirements: one ID for each requirement and the tests that prove it."
tags: [spec, docs]
timestamp: 2026-12-12T00:53:55Z
---

# Requirements

Each requirement has one ID. Each test carries the ID of the requirement that it proves, as `@pytest.mark.req("REQ-NN")`.

## Quickstart
```bash
uv run pytest -q -m 'req' --co | tail -1                      # every test has a requirement ID
uv run python -m devkit_lints.lint_tests | grep TL-05          # no output: no test without an ID
```

- **Source:** the rules in `AGENTS.md`, the rows in `docs/limits.md` and the decisions in `docs/adr/`.
- **Add a requirement:** add a row here, then a test with its ID. Never reuse an ID.

## Requirements
| ID | Requirement | Source | Verify |
|---|---|---|---|
| REQ-01 | The reader finds the real format from the content. The extension only splits `txt` from `csv`. | README.md | test |
| REQ-02 | The reader reads CSV, TXT, Excel, ODS and HTML tables with no model call. | ADR 0003 | test |
| REQ-03 | The reader reads CAMT.053, OFX and MT940 by code. It never calls a model for them. | AGENTS.md rule 1 | test |
| REQ-04 | The reader reads the text of a digital PDF with no model call. | ADR 0003 | test |
| REQ-05 | The local model reads scans and photos. It reads a digital page again when the page fails a check. | ADR 0001 | test |
| REQ-06 | An input over a size, zip or quality limit is refused with a stable error code. | docs/security.md | test |
| REQ-07 | A saved recipe is used first, then known column names. The model drafts a recipe only for an unknown layout, with at most 2 revisions. | AGENTS.md rule 1 | test |
| REQ-08 | Dates, amounts, signs and currency are normalised exactly, with at most 24 amount digits. | docs/architecture.md | test |
| REQ-09 | The bank comes from evidence in the file. A statement points at one bank or at none. | docs/architecture.md | test |
| REQ-10 | Each account in a file gets its own result. | ADR 0011 | test |
| REQ-11 | Gates check the balance chain, the sums, the dates and the row count. A failed gate gives `needs_review` with its reasons. A wrong file never ends `ok`. | docs/architecture.md | test |
| REQ-12 | A run emits a `StatementReport` (schema `3.1`), a formula-safe CSV and `ProcessMetadata`. A schema change needs a new version. | ADR 0005 | test |
| REQ-13 | A bad document gives `status="failed"` and a stable `error_code`. Only a configuration error raises. | AGENTS.md rule 3 | test |
| REQ-14 | The raw file stays only for `failed` and `needs_review` runs, unless `keep_files` says otherwise. | README.md | test |
| REQ-15 | The library, the CLI, the REST API and the MCP server use one service and give the same result. | ADR 0006 | test |
| REQ-16 | The CLI commands parse, inspect, validate and check, with stable exit codes. | docs/cli.md | test |
| REQ-17 | The REST API serves parse and validate on loopback, with one error body. | docs/interfaces.md | test |
| REQ-18 | The MCP server serves the same tools, inside the allowed roots and deadlines. | docs/interfaces.md | test |
| REQ-19 | The worker reads one framed job on stdin or a socket and answers with one framed reply. | ADR 0010 | test |
| REQ-20 | The containers run hardened, and the edge passes only the allowed hosts and paths. | docs/container.md | test |
| REQ-21 | The background servers start, report and stop by command. | docs/servers.md | test |
| REQ-22 | A job can be cancelled and has a deadline. Only one model call runs at a time. | AGENTS.md rule 4 | test |
| REQ-23 | A model host must be loopback. The offline guard blocks every other connection. | AGENTS.md rule 2 | test |
| REQ-24 | Logs, events, metrics and run records hold IDs, counts and times, never document text. | AGENTS.md rule 2 | test |
| REQ-25 | Document text is untrusted. It cannot change what the model does or what the code accepts. | ADR 0004 | test |
| REQ-26 | The local dashboard shows runs, logs and model calls, and runs only the allowed actions. | ADR 0012, ADR 0016 | test |
| REQ-27 | The M1 budgets hold: one model, `num_ctx` 8192, timeouts, memory and speed. | docs/limits.md | test |
| REQ-28 | The code limits hold: 350 lines a module, complexity 10, the layer rules and the coverage gates. | AGENTS.md rule 5 | test |
| REQ-29 | Test data is synthetic, and each corpus file matches its truth file. | ADR 0008 | test |
| REQ-30 | With the real model, clean files reach row accuracy 0.985 with no silent error. | docs/limits.md | test |
| REQ-31 | The agent hooks and skill scripts do what their specs say, and fail open. | ADR 0009 | test |
| REQ-32 | Settings are checked when they load. A bad setting raises `ConfigurationError` with its name. | AGENTS.md rule 3 | test |
| REQ-33 | Each report row says who read it: `source` is `"ai"` when the vision model read its page, else `"code"`. | AI Act Art 50 | test |
| REQ-34 | A text model call refuses a prompt with an unmasked card, personal ID, long account number or IBAN. | GDPR Art 25, 32 | test |
| REQ-35 | Every Markdown file passes the STE check at the `ste_level` of `devkit.toml`, with the glossary terms. | AGENTS.md rule 6 | test |
| REQ-36 | Each fact on the public site comes from the code. An old fact fails the gate. | ADR 0017 | test |
