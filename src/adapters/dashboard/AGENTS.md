---
description: "Dashboard: the local web pages over the run database, bound to loopback only."
tags: [agents, dashboard]
timestamp: 2026-12-12T12:00:00Z
---

# dashboard

**Bottom line:** the dashboard. It shows runs, events, metrics and the configuration from the run database, on a loopback address.

## Why

The owner checks runs on the laptop. The dashboard reads through `telemetry/` and has no other store ([ADR 0004](../../../docs/adr/0004-local-only-security.md)).

## How

| File | What it holds |
|---|---|
| `server.py` | The HTTP server, the host check and the security headers |
| `pages.py, log_pages.py, metrics.py` | The pages |
| `actions.py` | The buttons that change state |
| `config_page.py, inspector_page.py` | The config and MCP Inspector pages |
| `markup.py, style.py, tips.py, json_view.py` | HTML helpers |

- **Bind:** listen on a loopback address only (`LOOPBACK_BINDS` in `server.py`).
- **Wildcard bind:** `WILDCARD_BIND` is used only with `allow_wildcard`, for the published port of a container. Ruff `S104` is off on that line.
- **Data:** read runs only through `telemetry/`. With a sidecar, `serve` takes `connect` and `cancel` from `adapters/container/run.py`, and each query goes over the socket.
- **Run:** `uv run pytest src/adapters/dashboard`: runs the tests of this folder.
- **Tests:** `src/adapters/dashboard/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
