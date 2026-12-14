---
description: "ADR 0009: agent context files, skills and doc checks."
tags: [adr, docs]
timestamp: 2026-12-06T22:22:04Z
---

# ADR 0009: Agent context and docs

## Status

Accepted (2026-11-29)

## Context

- **Problem:** a coding agent that reads the whole repository wastes context and still misses rules.
- **Risk:** facts written from memory go stale.
- **Risk:** doc style drifts without a check.
- **Risk:** docs that cite code locations break on every refactor.

## Decision

- **Scoped rules:** we will keep one short agent instruction file at the root and one per layer. The root sends the agent to the layer file before an edit.
- **Skills per task:** we will give each repeatable task one project skill. Its description says what it does, then when to use it.
- **One style guide:** we will keep one writing guide with limits and templates. The root agent instruction file points every session to it.
- **Facts from code:** we will build the fact sheet from live code with a script. The script uses no network and no model. If the sheet and the code disagree, the code wins.
- **Checks before review:** we will lint style, links, commands and paths in every changed doc. A reviewer checks what scripts cannot.
- **Agnostic decisions:** we will name no paths, symbols or tunable values in decision records. A refactor does not make them stale.

## Consequences

- **Cost:** a renamed flag or limit needs a doc update. The checks catch dead paths, not wrong numbers.
- **Gap:** bold lead-ins, exact wording and template shape depend on a reviewer.
- **Revisit when:** agent tooling loads project context by itself.
