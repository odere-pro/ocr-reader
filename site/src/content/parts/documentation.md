---
description: "Site part 4: the documents, the commands, the API, the tools for agents and the error codes."
tags: [design, docs]
timestamp: 2026-12-29T20:00:00Z
---

# Documentation

You can call the app from the command line, from Python, over a REST API or as an MCP server. The rows in the tables of this part come from the code.

## What does not exist

- **No hosted service:** nobody runs the API for you. Start it on your own computer, as in [Start a server](run.md#start-a-server).
- **No package on PyPI:** install from the repository, as in [Install](run.md#install).
- **No login:** the API and the dashboard accept calls from your own computer only. See [Know the limits](privacy.md#know-the-limits).

## App commands

Press a command to copy it. Press the rest of its row to see the arguments.

{{cli}}

## Project commands

Press a command to copy it.

{{commands}}

## API endpoints

{{endpoints}}

## Example calls

Start the API first, as in [Start a server](run.md#start-a-server). The answers are real: an export sends each call and keeps the answer.

{{calls}}

## Error codes

A bad file gives a normal result with one of these codes.

{{errors}}

## Tools for AI agents

The MCP server has these tools. The [guide](../../../../docs/interfaces.md#mcp-server) says how to connect an agent.

{{tools}}

## All documents

Each guide and each decision record has its own page.

{{docs}}
