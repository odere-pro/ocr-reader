# ocr-run

Start, check and stop the ocr-reader servers, and run the CLI on a file.

## Get started

```bash
uv run ocr-reader servers status
```

- **Problem:** a server that is off, or a port held by Docker or another folder, stops a start.
- **Arguments:** `[start | stop | status | restart] [api | mcp | dash]`; the skill uses `ocr-reader servers`, `doctor`, `inspect` and `parse`.
- **Claude loads it:** when asked to run, start, stop or serve the app, when a port is taken, or to try a file.

## Folder

```text
ocr-run/
  SKILL.md   # commands, states, what to do
```
