---
description: "ADR 0010: a reader in its own process for host apps."
tags: [adr, docs]
timestamp: 2026-12-06T22:22:04Z
---

# ADR 0010: Out-of-process reader for host apps

## Status

Accepted (2026-11-30)

Amended by [ADR 0015](0015-sidecar-image-for-operations.md): the servers run from the core image, and the sidecar image keeps the one route out.

## Context

- **Untrusted input:** a statement file is the least trusted thing the host app touches. Native libraries parse it.
- **Permanent ids:** a host app derives ids from our fields and stores them for good.
- **Local only:** documents stay on the machine. The host app must not open a network port to us.
- **Other users:** people and agents still need the web API, its documentation page, the agent protocol and the dashboard.
- **Platform fact:** on a desktop virtual machine, the option that stops outgoing traffic of a published container has no effect.

## Decision

- **Pipe, not port:** we will serve a host app over a pipe from a container without a network. The pipe carries length-prefixed frames.
- **Socket for a host app in a container:** we will serve the same frames on a Unix socket. The socket is in a shared volume. Each container life serves one connection and has no network.
- **Nothing kept:** we will keep no file, result or log in that container after a job.
- **Hard end:** we will end the process when a job passes its limit, native code included.
- **No model inside:** we will read only what needs no model there, and name the reason for the rest.
- **Separate images:** we will build the pipe worker and the servers as two images from one build. Thus the worker holds no server code.
- **No route out:** we will put each server on a network without a route out. One forwarder that reads no document sits in front of the servers.
- **Health in every image:** we will give each service a check of its own.
- **Logs without content:** we will write logs to the existing local database, and only fields named in a list.
- **Response choice:** we will let a host ask for a CSV response in place of the report. It holds the fields the host needs to keep its ids. The default response stays the report, and an older image refuses the option.
- **Exact fields:** we will bump the schema version on a breaking change to a field a host app can hash.

## Consequences

- **Contained parser:** a taken-over parser has no network, no files and no past jobs.
- **Cost:** the host app needs a container engine running, and must handle its absence.
- **Cost:** one more process forwards every server request, and it keeps a route out.
- **Limit:** scans and photos need the model outside the containers.
- **Revisit when:** the desktop engine can close a published network.
