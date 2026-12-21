---
description: "CLI: the ocr-reader command, its subcommands and its exit codes."
tags: [agents, cli]
timestamp: 2026-12-12T12:00:00Z
---

# cli

**Bottom line:** the `ocr-reader` command. It parses files, starts the servers and manages recipes. Each result has a stable exit code.

## Why

The CLI is one of the interfaces of one service ([ADR 0006](../../../docs/adr/0006-one-service-three-interfaces.md)).

## How

| File | What it holds |
|---|---|
| `app.py` | The Typer app and the subcommands |
| `parsing.py` | Output formats, the progress lines and file writes |
| `wording.py` | The words for each stage, result, gate and error code |
| `options.py` | Config and truth file options |
| `exits.py` | `EXIT_CODES`: the exit code of each error code |
| `offline.py` | `inspect` and `validate`, with no model |
| `serve.py, servers.py, port_owner.py` | Start, stop and check the servers |
| `share.py` | Send a run to a running server |

- **Imports:** only the CLI can import a sibling interface, and only inside a function (`serve-mcp`).
- **Help text:** `tests/snapshots/cli.json` pins it. `UPDATE_SNAPSHOTS=1` rewrites it.
- **Run:** `uv run pytest src/adapters/cli`: runs the tests of this folder.
- **Tests:** `src/adapters/cli/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
