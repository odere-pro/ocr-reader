---
description: "Developer experience: one command for each question, the change gates and the 4 enforcement layers."
tags: [runbook, docs]
timestamp: 2026-12-20T12:00:00Z
---

# Developer experience

One command for each question that a person or an agent asks during a change. Each rule that a machine can check is a hook, a lint or a test.

## Quickstart

```bash
make dev setup                         # one time
make help                          # each target with one line of help
make app help                      # the run targets, their parameters and examples
make dev verify BASE=main      # ruff on the changed files, then the tests that the change reaches
make dev slice BASE=main         # each commit stays at 300 production lines or fewer
make check                         # the gate before each commit
```

## One command for each question

| Question | Command |
|---|---|
| Which targets are there? | `make help` |
| Is the app ready to run? | `make app doctor` |
| Does the app work at all? | `make app try` |
| How do I parse my own files? | `make app parse IN=<file or folder>` |
| Which parameters are there? | `make app help` |
| Is my change safe to commit? | `make check` |
| Which tests does my change reach? | `make test changed BASE=main` |
| Did a fast run fail, and is it fixed? | `make test fast` |
| Is each commit small enough? | `make dev slice BASE=main` |
| Do the dashboard pages still work after a change? | `make test ui`, then `make dev ui` |
| Does the public site still build after a docs change? | `make test site`, then `make dev site-build` and `make test site-e2e` |
| Is a fact on the public site old? | `make dev site-data`, then `git diff site/data` |
| Can `main` take my branch? | `make dev land` |
| Do the servers and the containers run? | `make server status` |
| Where does a change go? | `uv run python .claude/skills/ocr-map/scripts/map.py` |
| What is the exact flag, code, limit or model route? | `uv run python .claude/skills/ocr-facts/scripts/facts.py --section models` |
| Does the model still pass the eval thresholds? | `uv run python .claude/skills/ocr-eval/scripts/evals.py results` |

- **Fast loop:** `test fast` runs the last failures first and stops at the first failure. `test changed` runs only the tests that the change reaches.
- **Full gate:** `make check` runs the full suite, the coverage gates and the four lints. Run it before each commit.
- **Land:** `make dev land` stops on open changes, runs `make check`, then fast-forwards `main`. It never pushes. It does not merge.

## How the rules are enforced

The rules have 4 layers. Each layer stops a fault earlier and at a lower cost than the next layer.

| Layer | When | What it stops | Where |
|---|---|---|---|
| Hooks | At the tool call, before the action | A model host off the loopback list in a shell command, personal data, a Python file that `ruff` cannot fix | The kit plugins `gateway-guard`, `pii-guard` and `house-rules` in `.claude/settings.json`, `[hooks]` in `devkit.toml` |
| `make check` | Before each commit | A failed test, low coverage, a comment in code, a bad front matter, a folder without `AGENTS.md` | `Makefile`, `tests/` |
| Import contracts | In `make check`, as `lint layers` | An import across the layers, a core import of an infrastructure library, two entry points that import each other | `[tool.importlinter]` in `pyproject.toml` |
| Reviews | Before a merge | Faults of judgement that pass each check, a pattern or decision that drifts | The `architecture-reviewer` agent, `docs/patterns.md`, the Enforcement table of each ADR |

- **Machine rule:** a rule that a machine can check is a hook, a lint or a test, not a sentence in a doc.
- **Person rule:** a rule that only a person can check is a row in a review table.

## See also

- **Targets:** [make-targets.md](make-targets.md).
- **Patterns:** [patterns.md](patterns.md).
- **Limits:** [limits.md](limits.md).
