---
description: "ADR 0008: the rules for test data and for evidence."
tags: [adr, docs]
timestamp: 2026-12-06T22:22:04Z
---

# ADR 0008: Test data and evidence policy

## Status

Accepted (2026-11-29)

## Context

- **Need:** tests must be fast, offline and safe to publish.
- **Risk:** a real statement in the repository leaks personal data.
- **Risk:** a test suite that calls a model is slow and fails at random.
- **Evidence:** model benchmarks and experiment logs are large and rarely read.

## Decision

- **Synthetic only:** we will commit only generated, fictional statements, each with a ground-truth file. The generator uses a fixed seed.
- **Small corpus:** we will limit the size of the test corpus and check it in a test.
- **Out of version control by default:** we will commit no documents and no extracted data outside the fixture folders.
- **Replay by default:** we will replay recorded model answers in the default test run. It needs no model server.
- **Real model on request:** we will mark real-model tests, skip them by default and run them with one explicit command.
- **No evidence in the tree:** we will keep no benchmark tooling or experiment log in the repository. Guides keep the results.
- **No dev tooling ships:** we will fail a test if benchmark code enters the runtime package.

## Consequences

- **Fast suite:** the default run is offline and deterministic.
- **Cost:** re-measuring a model needs new tooling.
- **Blind spot:** synthetic data can leave out layouts that real banks use.
- **Revisit when:** real statements show a gap the synthetic corpus missed.
