---
description: "Dashboard: the JSON, the actions and the built pages over the run database, bound to loopback only."
tags: [agents, dashboard]
timestamp: 2026-12-12T12:00:00Z
---

# dashboard

**Bottom line:** the dashboard. It shows runs, events, metrics and the configuration from the run database, on a loopback address. Python gives JSON and runs the actions. The pages are built files from [dashboard-ui](../../../dashboard-ui/AGENTS.md).

## Why

The owner checks runs on the laptop. The dashboard reads through `telemetry/` and has no other store ([ADR 0004](../../../docs/adr/0004-local-only-security.md)). The pages run as a small local app ([ADR 0016](../../../docs/adr/0016-dashboard-as-a-local-app.md)).

## How

| File | What it holds |
|---|---|
| `server.py` | `serve`, the addresses, the host check and the security headers |
| `dashboard.py` | `Dashboard`: opens the run database read-only and builds the reply of each address |
| `views/` | The JSON builders: `numbers.py` (Overview and Metrics), `jobs.py` (Progress), `listings.py` (Runs and Logs), `run.py`, `sql.py`, `config.py`, `inspector.py` |
| `views/cells.py`, `views/events.py` | Tables, cells and numbers as JSON; the log events and the model calls |
| `metrics.py`, `tips.py` | The numbers and tables of the metrics; the help texts |
| `actions.py` | The four actions, the page token and the `Origin` check |
| `context.py` | `DashboardContext`: what the starter gives, such as the config and the inspector switch |
| `static_files.py` | Reads the built files that `manifest.json` lists |
| `static/` | The built pages. Never edit them by hand |

- **Bind:** listen on a loopback address only (`LOOPBACK_BINDS` in `server.py`).
- **Wildcard bind:** `WILDCARD_BIND` is used only with `allow_wildcard`, for the published port of a container. Ruff `S104` is off on that line.
- **Pages:** a page address answers with `index.html`, and `/api/<page>` answers with its JSON. `dashboard-ui/src/pages.ts` reads that JSON. Change it and the builder in one commit.
- **Built files:** only a name in `manifest.json` is served. After a change of the source, run `make dev ui`, then restart the server. It reads the files once, at its start.
- **Policy:** `SECURITY_HEADERS` allows no inline script, no inline style and no other host. Do not widen it.
- **No HTML here:** give text as data. Svelte escapes it.
- **Data:** read runs only through `telemetry/`. With a sidecar, `serve` takes `connect` and `cancel` from `adapters/container/run.py`, and each query goes over the socket.
- **Run:** `uv run pytest src/adapters/dashboard`: runs the tests of this folder.
- **Tests:** `src/adapters/dashboard/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
