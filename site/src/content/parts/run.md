---
description: "Site part 2: install the app, parse a sample, add the model and run the tests."
tags: [design, docs]
timestamp: 2026-12-29T20:00:00Z
---

# Run it and test it

You install the app with three commands and parse a sample with one. You need Python 3.12 and the package manager uv, and no model for the sample.

## Install

Install [uv](https://docs.astral.sh/uv/) first. Then get the code:

```bash
git clone https://github.com/odere-pro/ocr-reader.git
cd ocr-reader
uv sync --extra api --extra mcp
```

## Parse a sample

The repository has synthetic statements, so you can try the app with no private data and no model.

```bash
uv run ocr-reader parse samples/formats/eurobank_debit_credit.csv
```

The command prints the result, the row count and who read the file. The report and the CSV are in a new folder in `out/`. To read your own file, change the path.

## Add the model for scans and photos

Install [Ollama](https://ollama.com). Then get the model and check it:

```bash
ollama pull qwen3.5:9b
ollama cp qwen3.5:9b qwen3.5:latest
uv run ocr-reader doctor
```

> [!NOTE]
> The app runs only a model build with a recorded test result. If `doctor` refuses your build, read [Model builds](../../../../docs/model-builds.md).

A page takes minutes, not seconds. The [chart of the parse times](architecture.md#how-long-a-parse-takes) has the measured values.

## Use it in your own code

```python
from ocr_reader import parse_statement

result = parse_statement("samples/formats/eurobank_debit_credit.csv")
if result.ok:
    for row in result.report.transactions:
        print(row.booking_date, row.amount, row.description)
else:
    print(result.metadata.status)
```

## Start a server

| You want | Command | Guide |
|---|---|---|
| A REST API | `uv run ocr-reader serve-api` | [REST API](../../../../docs/interfaces.md#rest-api) |
| Tools for an AI agent | `uv run ocr-reader serve-mcp` | [MCP server](../../../../docs/interfaces.md#mcp-server) |
| A dashboard of all runs | `uv run ocr-reader dash` | [Command line](../../../../docs/cli.md) |
| Containers | `make image up` | [Containers](../../../../docs/container.md) |

## Run the tests

```bash
make dev setup
make test fast
make check
```

`make test fast` stops at the first failure. `make check` is the full gate before each commit.

The [table of commands](documentation.md#project-commands) has all others.
