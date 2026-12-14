---
description: "ADR 0005: one output contract and stable error codes."
tags: [adr, docs]
timestamp: 2026-12-06T22:22:04Z
---

# ADR 0005: Output contract and error codes

## Status

Accepted (2026-11-29)

## Context

- **Client:** a host app codes against one report shape and one list of errors.
- **Versioned:** a schema change must be visible and deliberate.
- **Honest:** a result must say whether its data is verified.
- **Uniform:** the CLI, REST API and MCP server must report the same error the same way.

## Decision

- **Versioned schema:** we will version the report and metadata schemas. A breaking change bumps the version.
- **Snapshot check:** we will compare the live JSON schema with a stored snapshot per version. Any drift fails the build.
- **Fixed CSV:** we will keep a fixed, ordered column set in the standard CSV.
- **Three statuses:** we will report "ok" when every gate passed. Else we will report "needs review" with output and reasons, or "failed" with an error code. A caller can use nothing of a failed run as data.
- **One error table:** we will map each error code to one exit code, HTTP status, hint and retry advice. Every interface reads that table.
- **Unknown codes:** we will map them to the internal error.
- **Bad files never raise:** we will return "failed" with a code for a document problem. Only a caller mistake raises.

## Consequences

- **Stable integration:** a host app branches on status and error code, never on message text.
- **Cost:** every new field changes the snapshot and needs a schema review.
- **Coarse batch exit:** a batch parse exits with a summary code. Per-error exit codes come from single-file commands.
- **Revisit when:** a client needs a streaming or partial result.
