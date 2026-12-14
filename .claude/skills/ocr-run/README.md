---
description: "Skill ocr-run: start, check and stop the servers, and run the CLI on a file."
tags: [readme, skills]
timestamp: 2026-12-06T22:22:05Z
---

# ocr-run

Start, check and stop the ocr-reader servers, and run the CLI on a file.

## Get started

```bash
uv run ocr-reader servers status
```

- **Problem:** a server that is off stops a start. A port that Docker or another folder holds also stops a start.
- **Arguments:** `[start | stop | status | restart] [api | mcp | dash]`; the skill uses `ocr-reader servers`, `doctor`, `inspect` and `parse`.
- **Claude loads it:** when the user asks to run, start, stop or serve the app. It also loads it when another program holds a port, or to try a file.

## Folder

```text
ocr-run/
  SKILL.md   # commands, states, what to do
```
