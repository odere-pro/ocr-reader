---
title: ocr-reader
description: "Local-first bank statement parser: CSV, TXT, Excel/XLSX, ODS, SpreadsheetML/HTML-XLS, PDF, photos, MT940, OFX and CAMT.053 to one standard schema (CLI, API, MCP)."
version: 0.1.0
license: MIT
language: python
llms_txt: llms.txt
tags:
  - bank-statements
  - ocr
  - document-parsing
  - local-first
  - offline
  - ollama
  - local-llm
  - camt053
  - mt940
  - ofx
  - pdf
  - csv
  - fastapi
  - mcp
  - ports-and-adapters
  - python
---

# ocr-reader

Turn any bank statement file into one verified standard report and CSV, fully offline on your machine. Read the idea and the docs on the [ocr-reader site](https://odere-pro.github.io/ocr-reader/).

- **Inputs:** CSV, TXT (delimited or fixed-width), Excel (`.xlsx`, `.xlsm`, `.xlsb`, `.xls`), `.ods` and SpreadsheetML 2003. Also HTML tables saved as `.xls`, CAMT.053 XML, OFX/QFX and MT940.
- **Page inputs:** digital PDFs, scanned PDFs, and photos (`PNG`, `JPG`, `TIFF` (multi-page too), `WebP`, `GIF`, `BMP`, `HEIC`).
- **Outputs:** `StatementReport` JSON (schema `3.1`), standard CSV, and `metadata.json` with timings, gates, and model calls.
- **AI label:** each report row has `source`. The value is `ai` when the vision model read the row, else `code`.
- **Kept files:** the raw file stays only for `failed` and `needs_review` runs. The setting `keep_files` changes that.
- **Interfaces:** Python library, CLI, REST API (FastAPI), MCP server, and a stdio worker for host apps. A local dashboard shows every run.
- **Privacy:** local model servers only. No document leaves your machine.

## How It Works

1. **Guard and sniff:** check file size and zip limits. Detect the real format by content. The extension only splits `txt` from `csv`.
2. **Read:** read structured files and digital PDFs with no model call. The local model reads scans and photos, and re-reads a digital page that fails a check.
3. **Extract and transform:** match a recipe (one tested TOML converter per format), else known column names. Only then the model drafts a recipe, with at most 2 revisions.
4. **Gates:** check the balance chain, opening plus sum equals closing, dates, and row count. A failed gate returns `needs_review` with reasons.
5. **Emit:** write `report.json`, `parsed.csv`, and `metadata.json`. Record the run in SQLite.

## What It Does Not Do

- **No advice:** it does not categorise, budget or give financial advice. It only reads what the file says.
- **No cloud:** it does not send a document to a cloud model or to any host off this machine.
- **No silent guess:** it does not return `ok` for a row that a gate cannot prove. A person checks each `needs_review` run.
- **No action:** it does not pay, send or change anything at a bank.

## Quickstart

### 1. Install

```bash
uv sync --extra api --extra mcp   # add --extra heic for HEIC photos
ollama pull qwen3.5:latest        # only for scans, photos, and new formats
```

### 2. CLI

```bash
uv run ocr-reader inspect statement.xlsx        # type, bank, header, rows; no model call
uv run ocr-reader parse statement.pdf           # exit 0 ok, 2 needs review, else failed
uv run ocr-reader dash --db out/ocr-reader.db   # http://127.0.0.1:8771
```

### 3. Python Library

```python
from ocr_reader import parse_statement

result = parse_statement("statement.pdf")
if result.ok:
    for tx in result.report.transactions:
        print(tx.booking_date, tx.amount, tx.description)
print(result.metadata.status)  # ok | needs_review | failed
print(result.metadata.quality.straight_through)  # True = verified, no manual fix
```

### 4. REST API

```bash
uv run ocr-reader serve-api --host 127.0.0.1 --port 8000
# OpenAPI docs: http://127.0.0.1:8000/docs
```

### 5. MCP Server and Inspector

```bash
uv run ocr-reader serve-mcp                # stdio
uv run mcp dev src/adapters/mcp/server.py  # MCP Inspector
```

### 6. Docker

```bash
make image build                    # worker, server and inspector images
docker compose up -d --wait   # API :8000, MCP :8090, dashboard :8770
```

## Output Schema

Schema version `3.1`. Standard CSV columns:

```text
transaction_id, booking_date, value_date, description, amount, currency, balance,
counterparty, reference, bank, account, source_file, source_page, source_row, extra,
bank_reference
```

- **Accounts:** `accounts` has one record per account and currency. `account_index` of a row points into it.
- **Dates:** ISO `YYYY-MM-DD`.
- **Amounts:** signed Decimal strings. Money out is negative.
- **Extra columns:** unmapped source columns stay as JSON in `extra`.
- **Status:** `ok`, `needs_review`, or `failed`. A failure carries a stable `error_code` and never crashes your app.

Details: [docs/interfaces.md](docs/interfaces.md), [docs/errors.md](docs/errors.md).

## Local Model

| Setting | Value |
|---|---|
| Model | `qwen3.5:latest` for every model task |
| Server | Ollama or a local OpenAI-compatible server on loopback. Cloud models are refused |
| Used for | Scanned pages, photos, layouts that no recipe or column name reads, the bank of such a layout |
| Not used for | CAMT.053, OFX, MT940, and any other structured file whose layout has a saved recipe |

Why one model: [ADR 0001](docs/adr/0001-model-and-architecture.md). Setup and memory: [docs/models.md](docs/models.md).

## Documentation Map

| Doc | Holds |
|---|---|
| [docs/architecture.md](docs/architecture.md), [docs/system-design.md](docs/system-design.md) | Layers, pipeline, recipes, gates, bank detection; the system diagrams |
| [docs/interfaces.md](docs/interfaces.md) | Library, REST API, and MCP tools |
| [docs/cli.md](docs/cli.md) | Commands, exit codes, dashboard, metrics, logs |
| [docs/container.md](docs/container.md) | Worker, server and inspector images, health checks, protocol, logs |
| [docs/budget-buddy.md](docs/budget-buddy.md) | How the Budget Buddy app reads files through the worker |
| [docs/errors.md](docs/errors.md) | Error codes with exit code and HTTP status |
| [docs/models.md](docs/models.md) | Local model setup and settings |
| [docs/configuration.md](docs/configuration.md) | Every `ocr-reader.toml` key with its default |
| [docs/make-targets.md](docs/make-targets.md) | Every `make` target and the facts behind it |
| [docs/security.md](docs/security.md) | Local-only rules and input limits |
| [docs/limits.md](docs/limits.md) | Limits and access rules, each with its test |
| [docs/requirements.md](docs/requirements.md) | Requirement IDs that each test carries |
| [docs/servers.md](docs/servers.md) | Run the API, MCP server and dashboard in the background |
| [docs/adr/README.md](docs/adr/README.md) | Index of the decision records |
| [docs/STYLE.md](docs/STYLE.md) | Writing rules for every Markdown file |
| [samples/README.md](samples/README.md) | Synthetic sample files and ground truth |
| [AGENTS.md](AGENTS.md) | Rules and commands for coding agents |
| [src/AGENTS.md](src/AGENTS.md) | Map of the feature folders, each with its `AGENTS.md` and `TODO.md` |
| [llms.txt](llms.txt) | Index of these docs for other agents, in the llms.txt format |

## Development

```bash
make dev setup       # install all extras and dev tools
make dev format      # ruff format and safe lint fixes
make test all        # parallel suite, timing tests, two coverage gates, 360 s CPU budget; no model server
make test fast   # no coverage, stops at first failure, skips slow, timing and model tests
make lint all        # ruff check, ruff format --check and pyright
make lint types   # pyright over src, tests, docker and .claude/skills
make check       # test, lint, structure, code and context lints
make app parse       # parse samples/statements (IN=, OUT=, ...; see make app help)
make dev ci          # lint, typecheck, test; stops at first failure
make server start       # api, mcp and dash in the background; make server stop ends them
make test model  # real local model tests (slow, opt-in)
UPDATE_SNAPSHOTS=1 uv run pytest src/domain/kernel/report/tests/test_contract.py   # after a deliberate schema change
```

## License

MIT, see [LICENSE](LICENSE). Swagger UI in `src/adapters/api/swagger/` is Apache-2.0, see its own [LICENSE](src/adapters/api/swagger/LICENSE).
