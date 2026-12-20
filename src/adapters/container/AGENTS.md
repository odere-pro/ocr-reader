---
description: "Container: the start of the api, mcp and dashboard in one container, with health and the inspector switch."
tags: [agents, container]
timestamp: 2026-12-12T12:00:00Z
---

# container

**Bottom line:** the container entry point. It starts the API, the MCP server and the dashboard, each inside a function.

## Why

The core image runs all servers, and the sidecar image runs the model route and the run store. The start code is the only place that imports all servers.

## How

| File | What it holds |
|---|---|
| `run.py` | Start and stop the servers |
| `edge.py` | The port forwards |
| `health.py` | The health check |
| `inspector.py` | The MCP Inspector switch |
| `__main__.py` | The entry point |

- **Imports:** only `run.py` starts `api`, `mcp` and `dashboard`, each inside a function.
- **Docs:** [docs/container.md](../../../docs/container.md).
- **Bind and work folder:** `run.py` binds `0.0.0.0` and uses `/tmp` as the work folder. Both are safe only inside the container: Docker publishes the port, and `/tmp` is the size-capped tmpfs of the container. Ruff `S104` and `S108` are off on those lines.
- **Run:** `uv run pytest src/adapters/container`: runs the tests of this folder.
- **Tests:** `src/adapters/container/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
