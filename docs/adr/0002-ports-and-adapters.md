---
description: "ADR 0002: ports and adapters, with tests that hold the layer rules."
tags: [adr, docs]
timestamp: 2026-12-06T22:22:04Z
---

# ADR 0002: Ports and adapters, enforced by tests

## Status

Accepted (2026-11-29)

## Context

- **Problem:** parsing rules mixed with files, HTTP, SQL or model calls are hard to test and hard to swap.
- **Testable:** the core must run in tests with fakes and no I/O.
- **Replaceable:** a reader, a model client or a store must change without touching the rules.
- **Independent:** each interface must work without the others.
- **Risk:** a layering rule that only a doc states breaks at the first shortcut.

## Decision

- **Three layers:** we will split the code into domain, application and adapters. Dependencies point inward only.
- **Pure domain:** we will keep the domain layer free of I/O, frameworks and infrastructure packages.
- **Ports:** we will declare each outside dependency as an interface in the application layer. Adapters implement it.
- **One composition root:** we will build the parse service from configuration in a single module. The core never imports it.
- **Separate interfaces:** we will let interfaces share the core and the run store only. They never import each other at load time.
- **Tests enforce it:** we will fail the build on any break of the layer rules. An import test in the normal test run finds it.

## Consequences

- **New dependency:** a library the core needs gets a port and an adapter, not a direct import.
- **Local swaps:** a new model server or store touches one adapter and the composition root.
- **Two exceptions:** the CLI and the container entry point start other interfaces, and only inside a function. Their dependencies stay optional.
- **Cost:** the import test parses every source file on each run.
- **Revisit when:** a second deployable splits out of the package.
