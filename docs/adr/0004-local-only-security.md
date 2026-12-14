---
description: "ADR 0004: the local-only security model."
tags: [adr, docs]
timestamp: 2026-12-06T22:22:04Z
---

# ADR 0004: Local-only security model

## Status

Accepted (2026-11-29)

## Context

- **Asset:** bank statements are personal financial data.
- **Threat:** data leaves over the network, through a proxy, or through a tunnel that looks local.
- **Threat:** a crafted file exhausts memory or disk.
- **Scope:** one user on one machine. There is no multi-user server.

## Decision

- **Loopback only:** we will accept only loopback hosts for the model server, and no setting widens that. We bind every interface to loopback on the host.
- **Check the process:** we will accept only a known local model server on the model port. We check it again before a call once a fixed time has passed.
- **No model elsewhere:** we will refuse a model that a local server runs on another machine.
- **No proxies, no redirects:** we will ignore proxy settings and follow no redirects in the HTTP client.
- **Network guard:** we will block every non-loopback DNS lookup and connection in CLI commands.
- **No API auth:** we will give the REST API and MCP server no login. The app refuses a non-loopback bind and tells the user to add a gateway.
- **Bounded input:** we will limit bytes, archive entries and ratio, pixels, pages and rows of every input.
- **Real type:** we will take the file type from the bytes, not the name.
- **Safe parsing:** we will parse XML with entity expansion off, and never run spreadsheet formulas or macros.

## Consequences

- **Minimal retention:** by default, we keep an uploaded file only when its run needs a person to look at it. The user can keep more or none.
- **Gap:** the network guard is on for the CLI and for servers started from the environment. It is off for an embedded app unless its configuration turns it on.
- **Gap:** the process check needs a port-owner tool. Without it, the check passes.
- **Remote use:** needs a gateway the user runs. The app never adds auth itself.
- **Revisit when:** the app must serve more than one user or machine.
