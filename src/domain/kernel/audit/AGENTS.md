---
description: "Audit: the audit event that each model call writes, with IDs, codes, counts and times only."
tags: [agents, audit]
timestamp: 2026-12-13T12:00:00Z
---

# audit

**Bottom line:** the audit event. Each model call records one `AuditEvent` with no document text.

## Why

A model call must be traceable without storing personal data ([ADR 0004](../../../../docs/adr/0004-local-only-security.md)).

## How

| File | What it holds |
|---|---|
| `audit.py` | `AuditEvent` |

- **No content:** an audit field holds no document text, no prompt and no answer.
- **Size:** 350 lines per module, complexity 10.
- **Run:** `uv run pytest src/domain/kernel/audit`: runs the tests of this folder.
- **Tests:** `src/domain/kernel/audit/tests/`. Tests of several features sit in `tests/`.
- **Open items:** [TODO.md](TODO.md).
