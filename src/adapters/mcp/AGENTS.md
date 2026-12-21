---
description: "MCP: the MCP server with its tools, its resources and its path sandbox."
tags: [agents, mcp]
timestamp: 2026-12-12T12:00:00Z
---

# mcp

**Bottom line:** the MCP server. Its tools parse files inside the sandbox roots and page the rows of a job.

## Why

The MCP server is one of the interfaces of one service ([ADR 0006](../../../docs/adr/0006-one-service-three-interfaces.md)).

## How

| File | What it holds |
|---|---|
| `server.py` | The FastMCP server and `roots_from_env` |
| `tools.py` | The tools |
| `resources.py` | The resources |
| `sandbox.py` | `PathSandbox` |
| `core.py` | Shared limits and models |

- **Check:** run `make server mcp` after a change to `server.py`.
- **Rows:** limit previews to `MAX_PREVIEW_ROWS = 100` and page rows by `job_id`.
- **Paths:** accept a file path only inside the `PathSandbox` roots (`--root`).
- **Text:** `tests/snapshots/mcp.json` pins the tool text.
- **Run:** `uv run pytest src/adapters/mcp`: runs the tests of this folder.
- **Tests:** `src/adapters/mcp/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
