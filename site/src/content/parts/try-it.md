---
description: "Home page part 3: install the app and parse a first file."
tags: [design, docs]
timestamp: 2026-12-26T12:00:00Z
---

# Parse your first file

You need Python 3.12 and the package manager uv. You need the model only for scans, photos and new layouts.

## Install

Install [uv](https://docs.astral.sh/uv/) first. Then get the code:

```bash
git clone https://github.com/odere-pro/ocr-reader.git
cd ocr-reader
uv sync --extra api --extra mcp
```

## Parse a sample

The repository has synthetic statements. You can try the app with no private data and no model.

```bash
uv run ocr-reader parse samples/formats/eurobank_debit_credit.csv
```

The command prints a short table with the result, the row count and who read the file. This sample gives `verified` and 45 rows. The report and the CSV are in a new folder in `out/`.

Then use your own file:

```bash
uv run ocr-reader parse statement.pdf
```

## Add the model for scans and photos

Install [Ollama](https://ollama.com). Then get the model and check it:

```bash
ollama pull qwen3.5:9b
ollama cp qwen3.5:9b qwen3.5:latest
uv run ocr-reader doctor
```

The app runs only a model build with a recorded test result. If `doctor` refuses your build, read the [model guide](../../../../docs/models.md).

A page takes about 50 to 300 seconds on a MacBook Pro M1.

## Use it in your own code

```python
from ocr_reader import parse_statement

result = parse_statement("statement.pdf")
if result.ok:
    for row in result.report.transactions:
        print(row.booking_date, row.amount, row.description)
else:
    print(result.metadata.status)
```

## Other ways to run it

| You want | Command | Guide |
|---|---|---|
| A REST API | `uv run ocr-reader serve-api` | [Interfaces](../../../../docs/interfaces.md) |
| Tools for an AI agent (MCP) | `uv run ocr-reader serve-mcp` | [Interfaces](../../../../docs/interfaces.md) |
| A dashboard of all runs | `uv run ocr-reader dash` | [CLI guide](../../../../docs/cli.md) |
| Containers | `make image build`, then `docker compose up -d --wait` | [Containers](../../../../docs/container.md) |
