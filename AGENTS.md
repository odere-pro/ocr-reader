---
description: "Root agent rules of ocr-reader: the goal, the layers, the rules, the commands and the skills."
tags: [agents, src]
timestamp: 2026-12-01T01:03:13Z
---

# AGENTS.md: ocr-reader

## Goal
`ocr-reader` turns a bank file (CSV, TXT, Excel, ODS, HTML-XLS, CAMT.053, OFX, MT940, PDF, photo) into one `StatementReport` (schema `3.1`). It also makes a formula-safe CSV and `ProcessMetadata`. It runs offline on a MacBook Pro M1 (32 GB RAM).

## Core Architecture
- **Layers:** `domain/` (pure) <- `application/` (use cases, ports) <- `adapters/`. The adapters are `cli`, `api`, `mcp`, `worker`, `container`, `readers`, `models`, `no_model`, `recipes`, `banks`, `store`, `telemetry` and `dashboard`. The source of the dashboard pages is [dashboard-ui/](dashboard-ui/AGENTS.md).
- **Composition root:** only `wiring.py` builds `ParseStatementService`.
- **Feature folders:** each folder in a layer is one feature. It holds its code, `AGENTS.md`, `TODO.md` and tests ([ADR 0013](docs/adr/0013-feature-folders.md)). [src/AGENTS.md](src/AGENTS.md) has the map. Read the `AGENTS.md` and `TODO.md` of a folder before you edit there.
- **Docs:** the map is in the root [README.md](README.md#documentation-map); decisions in `docs/adr/` ([0002](docs/adr/0002-ports-and-adapters.md), [0003](docs/adr/0003-deterministic-first.md), [0004](docs/adr/0004-local-only-security.md), [0007](docs/adr/0007-quality-limits-as-tests.md), [0009](docs/adr/0009-agent-context-and-docs.md)).

## Context layers
Stop at the first file that answers. `uv run python -m devkit_context for <paths>` lists them in this order.

| Layer | What it holds | Where |
|---|---|---|
| L0 | The goal, the rules and the commands | `AGENTS.md` |
| L1 | The kit house rules, loaded at the start of a session | `.claude/settings.json` |
| L2 | The rules, files and open items of one folder | `src/AGENTS.md`, `src/*/*/AGENTS.md`, `tests/AGENTS.md` |
| L3 | Specs, designs, runbooks and decisions | `docs/`, `docs/adr/` |
| L4 | The project skills | `.claude/skills/` |

## Non-Negotiable Rules
1. **Deterministic first:** never call a model for CAMT.053, OFX or MT940. For other structured files, call it only on the first file of an unknown layout or bank. After the pipeline saves a recipe for the layout, never call the model again.
2. **Local only:** model URLs stay on `allowed_model_hosts` (`127.0.0.1`, `::1`, `localhost`). Never log raw document text or PII.
3. **No crash on bad documents:** a bad file returns a `ParseResult` with `status="failed"` and a stable `error_code`. Only misconfiguration raises `ConfigurationError`.
4. **M1 budget:** keep `num_ctx = 8192`, one `model = "qwen3.5:latest"`, and `max_concurrent_model_calls = 1` (the `_ModelGate`).
5. **Simplicity:** modules stay at 350 lines or fewer and complexity at 10 or less (kit `lint_size` in `tests/test_size_limits.py`; ruff `C901`). Write no docstrings or comments: names, types and tests explain code. Put a needed fact in the docs (`tests/test_no_free_text.py`).
6. **Writing style:** every Markdown file follows S1-S8 in `docs/STYLE.md`. Write and lint it with the `ocr-docs` skill.
7. **Limits as tests:** put a measured limit or access rule in `docs/limits.md` with the test that holds it. Never write history notes.

## Commands
Each target is `make <group> <command> [PARAMETER=value]`. The groups are `app`, `server`, `dev`, `test`, `lint`, `eval` and `image`. `make <group>` lists the commands of one group. Only `make help` and `make check` have no group.

- `make dev setup`: install all extras and dev tools.
- `make dev format`: `ruff format` and safe `ruff check --fix`.
- `make test all`: one parallel pytest run, the `timing` tests alone (`make test timing`), under a CPU time budget (`docs/limits.md`). Then two coverage gates: core (`domain`, `application`) at 90%, adapters (`adapters`, `security.py`, `wiring.py`, `ocr_reader.py`) at 92%.
- `make test fast`: no coverage, last failures first (`--lf --ff`), stops at first failure, skips `slow` and `model`. `make test skills SKILL=ocr-map`: one skill's script tests.
- `make lint all`: `ruff check`, `ruff format --check` and `pyright`.
- `make lint types`: `pyright` over `src`, `tests`, `docker` and `.claude/skills`.
- `make check`: `make test all` and `make lint all`, then five lints. They check feature folders (`lint structure`), comments (`lint code`), docs (`lint context`), imports (`lint layers`) and tests (`lint tests`). `make dev ci`: lint, typecheck, test; stops at first failure.
- `make server start`, `make server stop`, `make server restart`, `make server status`: api, mcp and dash in the background; stop is SIGTERM, then SIGKILL.
- `make server api` and `make server mcp`: FastAPI with reload, MCP Inspector.
- `make test model`: real-model tests, opt-in. `make test ui` and `make dev ui`: test and build the dashboard pages of `dashboard-ui/`; both need Node. `make test site`, `make dev site`, `make dev site-build`: the same for [site/](site/AGENTS.md).
- `make dev site-data`: writes the facts of the code for the site. Run it after a change of a command, an option, a limit or a test result.
- `make help`: each group and its commands.
- `make app parse`, `make app try`, `make app doctor` and the other run targets: each CLI command with defaults and one parameter for each option. `make app help` lists them.
- `make test changed` and `make dev verify BASE=main`: the tests that a change reaches; verify also runs `ruff` on the changed files.
- `make dev slice BASE=main`: fails when one commit adds over 300 production lines in `src/` (pure moves do not count).
- `make dev land`: `make check`, then a fast-forward of `main` to the current branch. It never pushes.
- `make server status`: also shows the containers when Docker runs. [docs/dx.md](docs/dx.md) gives one command for each question.

## Project Skills
| Skill | Use |
|---|---|
| `ocr-map`, `ocr-facts`, `ocr-develop` | Find code and exact facts; change code test first; `drift.py` guards the idea. |
| `ocr-run`, `ocr-debug` | Start, check and stop servers; read scan logs, ask them questions, follow and debug a parse. |
| `ocr-verify`, `ocr-health`, `ocr-docs` | Checks before done; stability and speed budgets; write and lint Markdown. |
| `ocr-meta`, `ocr-git-commit`, `ocr-eval` | Query run stats, `docs/limits.md` rows and cassettes; lint commit messages and history; run the evals and read the verdict. |
| hooks, `architecture-reviewer` | The kit `house-rules` hooks run `ruff` after each edit and a stop check (`[hooks]` in `devkit.toml`); the read-only agent in `.claude/agents/` reviews layer, pattern and ADR Enforcement drift. |
