---
description: "ADR 0012: guarded dashboard actions and an inspector in its own container."
tags: [adr, docs]
timestamp: 2026-12-06T22:22:04Z
---

# ADR 0012: Guarded dashboard actions and a contained inspector

## Status

Accepted (2026-11-30)

## Context

- **Test page for tools:** the owner wants to try the agent tools by hand, from the dashboard.
- **Dangerous by design:** the test page can start any program as its own user.
- **Read-only so far:** the dashboard had no request that changes anything, so it had no guard against other pages.
- **Any page can send:** a page from another host can send a form to a local port.
- **Wanted at hand:** the owner asked for the test page to start with the servers. The owner also asked to stop a running job by hand.
- **Cloud was considered:** the owner asked for cloud models and then chose to stay local.

## Decision

- **Contained:** we will run the test page in a container of its own. It has no data and no route out. It reaches the agent server only.
- **On with the servers:** we will start it with the other containers. A click turns it off, and it stays off when only its own container restarts.
- **Cancel by request:** we will store a cancel as a run id in the run database. The process of the job looks there and stops by itself. Nobody kills a process.
- **No power over containers:** we will pass the click through a small file that only the two sides share. The dashboard never controls the container engine.
- **Distrust the file:** we will accept only a small, fresh, plain file with a known word from the other side.
- **Own secret:** we will let the test page make a new secret at each start. We never store, pass or log it.
- **Not on the host from a click:** we will never start the test page on the host from the dashboard.
- **Few actions:** we will allow only a named list of actions. Each needs the host, the origin and a secret of the page.
- **Settings are shown:** we will show the settings and never change them from the dashboard.
- **Fixed targets:** we will check only the configured local model, and link only to fixed local addresses.

## Consequences

- **Easy:** the owner can try the tools with one click and can see the settings in use.
- **Calls counted:** every model call has its tokens, its time and its result in the log.
- **Limit:** a start of all containers turns the test page on again.
- **Limit:** a program that took over the test page can undo its turning off. It still has no data and no route out.
- **Limit:** any program of the same user can read the secret of the test page while it is on.
- **Limit:** the agent server and the test page can reach each other.
- **Cost:** a third image, and a second package ecosystem to keep patched.
- **Revisit when:** the owner must change the settings from the dashboard, or wants a cloud model.
