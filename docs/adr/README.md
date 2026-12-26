---
description: "Index of the architecture decision records, one decision for each file."
tags: [readme, docs]
timestamp: 2026-12-06T22:22:04Z
---

# Architecture decision records

One decision per file, in the Nygard format.

## Quickstart

```bash
ls docs/adr
uv run python .claude/skills/ocr-docs/scripts/style_lint.py docs/adr/*.md
uv run python .claude/skills/ocr-docs/scripts/docs_check.py docs/adr/*.md
```

## Index

| ADR | Title | Status | Decision |
|---|---|---|---|
| [0001](0001-model-and-architecture.md) | One local model, recipes per format, verify everything | Accepted | Rules for structured files, one local model for images, recipes as data, gates on every result |
| [0002](0002-ports-and-adapters.md) | Ports and adapters, enforced by tests | Accepted | Three inward layers, ports for every outside dependency, one composition root |
| [0003](0003-deterministic-first.md) | Deterministic first, bounded model use | Accepted | Two model text tasks, schema-bound, masked, fenced and capped |
| [0004](0004-local-only-security.md) | Local-only security model | Accepted | Loopback hosts, a model-process check, no API auth, capped input |
| [0005](0005-output-contract-and-errors.md) | Output contract and error codes | Accepted | Versioned schema with snapshots, three statuses, one error table |
| [0006](0006-one-service-three-interfaces.md) | One service, three thin interfaces | Accepted | Library, CLI, REST and MCP call one service and return one report |
| [0007](0007-quality-limits-as-tests.md) | Quality limits as tests | Accepted | Size, complexity, coverage, types and lint fail the build |
| [0008](0008-test-data-and-evidence.md) | Test data and evidence policy | Accepted | Synthetic data only, replay by default, real-model tests opt in |
| [0009](0009-agent-context-and-docs.md) | Agent context and docs | Accepted | Scoped agent rules, one skill per task, facts from scripts, docs linted |
| [0010](0010-out-of-process-reader.md) | Out-of-process reader for host apps | Accepted | Pipe worker without a network, servers without a route out, logs without content |
| [0011](0011-per-account-results.md) | Per-account results in one report | Accepted | A file splits by account only when it names them all; gates judged per account |
| [0012](0012-dashboard-actions-and-inspector.md) | Guarded dashboard actions and a contained inspector | Accepted | Four guarded clicks, settings shown only, the test page contained, a cancel stored as a request |
| [0013](0013-feature-folders.md) | Feature folders | Accepted | Each layer is split by domain into feature folders, each with its docs, open items and tests |
| [0014](0014-foundations-and-domain-groups.md) | Foundations and domain groups | Proposed | Contracts hold the layers, closed codes, a clock port, narrow ports, domain groups and surfaces; `make lint layers` and `test_port_rules.py::test_each_port_has_at_most_two_methods` check them |
| [0015](0015-sidecar-image-for-operations.md) | Sidecar image for operations | Proposed | A core image without a route out, a sidecar image with the operations modules, one socket |
| [0016](0016-dashboard-as-a-local-app.md) | Dashboard as a local app | Accepted | A small app with script from its own server only, built files in the repo, a check for an old build |
| [0017](0017-public-docs-site.md) | Public docs site | Accepted | A site built from the docs, live results with the failures, a deploy job with few rights |

## Rules

- **Shape:** `# ADR NNNN: <title>`, then Status, Context, Decision, Consequences, in that order. An optional last section, Enforcement, holds one table: Rule | Gate | Fails when.
- **No project specifics:** no repo paths, symbols, flags, configuration keys, commit SHAs or tunable values. The code and guides hold them. The Enforcement table is the one exception: each gate names a test or a make target.
- **Concrete:** each Decision bullet is a rule you can test, written as "we will".
- **Limit:** 60 lines per ADR (`docs/STYLE.md`, rule S5).
- **Name:** `docs/adr/NNNN-<kebab-title>.md`. A new decision that replaces one sets `Superseded by` on the old ADR.
