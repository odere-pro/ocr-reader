---
description: "ADR 0006: one service with three thin interfaces."
tags: [adr, docs]
timestamp: 2026-12-06T22:22:04Z
---

# ADR 0006: One service, three thin interfaces

## Status

Accepted (2026-11-29)

## Context

- **Paths:** the app runs as a library, a CLI, a REST API and an MCP server.
- **Need:** the same file gives the same report on every path.
- **Risk:** logic copied into an interface drifts from the others.
- **Agent clients:** they have small context windows and must not read arbitrary files.

## Decision

- **One service:** we will build one parse service. Every interface only parses arguments, calls it and formats the answer.
- **Service lifetime:** we will build the service once per long-running interface and close it on shutdown.
- **Bytes in:** we will accept a path or bytes and work on bytes inside. Remote interfaces send bytes only.
- **Interface tag:** we will record which interface made each call. The tag is metadata and never changes the result or the cache key.
- **Bounded agent replies:** we will return totals and a capped preview from the MCP parse tool. Rows come through a paged tool with a capped page size.
- **Sandboxed paths:** we will refuse file paths in MCP unless the configuration sets roots. A path must resolve inside a root.
- **Parity test:** we will run the same file through every interface in one test and compare the reports.

## Consequences

- **One fix, every path:** a parsing fix lands once.
- **Extended:** the pipe worker of a later record calls the same service.
- **Gap:** the parity test covers a few fixtures, and not the worker.
- **Cost:** an agent needs extra calls to fetch all rows.
- **Revisit when:** an interface needs behaviour the service cannot express.
