---
description: "Background servers: run the API, the MCP server and the dashboard on the host."
tags: [runbook, docs]
timestamp: 2026-12-06T22:22:04Z
---

# Background servers

How to run the API, the MCP server and the dashboard in the background on the host. For Docker see [container.md](container.md).

## Quickstart

```bash
make server start                      # api :8000, mcp :8090, dash :8771, in the background
make server status                     # state, and who holds a port
make server restart                    # stops what runs, starts what is off
make server stop                       # SIGTERM, then SIGKILL after GRACE (10) seconds
make server clean                      # stop, then delete out/ (jobs, run database, logs)
```

## Rules

- **Files:** pids and logs go to `out/run/<name>.pid` and `out/run/<name>.log`. The log before is `<name>.log.1`.
- **Start:** waits up to 20 s for the port, and refuses a port another process holds. It names the holder and what to do.
- **Failed start:** a server that exits prints its last log lines, and `start` exits 1.
- **Restart:** stops what runs, starts what is off.
- **Take over:** `--take-over` sends SIGTERM to an ocr-reader of another folder, never SIGKILL.

## See also

- **Commands:** [cli.md](cli.md)
- **Limits:** [limits.md](limits.md)
