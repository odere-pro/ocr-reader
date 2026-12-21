---
name: ocr-run
description: 'Start, check, restart and stop the ocr-reader servers on the host or in Docker, and run the CLI on a file. Use when asked to run, start, stop, restart or serve the app, when a server is off or its port is taken, or to try a file.'
argument-hint: '[start | stop | status | restart] [api | mcp | dash]'
allowed-tools: Read, Glob, Grep, Bash(uv run ocr-reader *), Bash(uv run --all-extras ocr-reader servers *), Bash(make server start*), Bash(make server stop*), Bash(make server status*), Bash(make app doctor*), Bash(make app try*), Bash(make app parse*), Bash(make app help*), Bash(make server restart*), Bash(docker compose ps*), Bash(curl -s http://127.0.0.1:*)
---

# ocr-run

Run ocr-reader locally. Servers run in the background. Their pids and logs are in the folder `run/` in `out/`.

## Run

```bash
uv run --all-extras ocr-reader servers start            # or name some; exit 1 if one did not come up
uv run ocr-reader servers status --json                 # state, and who holds a port, with what to do
uv run --all-extras ocr-reader servers restart          # stops gracefully what runs, starts what is off
uv run ocr-reader servers stop --grace 10               # SIGTERM, then SIGKILL after 10 s
curl -s http://127.0.0.1:8000/health/ready              # api readiness
uv run ocr-reader doctor                                # model server and recipes
uv run ocr-reader parse tests/corpus/hb_export.csv --out out   # exit 0 verified, 2 review, 1 failed
make app try                                                # the same as make targets; make app help lists them
make app parse IN=tests/corpus/hb_export.csv                # IN= OUT= and one parameter for each CLI option
```

## Sample

```text
$ uv run ocr-reader servers status
│ api    │     │ http://127.0.0.1:8000 │ held by docker │
api: Docker (ocr-reader-edge-1); same code: docker compose restart api; new code: docker compose up -d --build --wait
```

## Servers

| Server | Port | Check | Log in `out/` |
|---|---|---|---|
| `api` | 8000 | `curl -s http://127.0.0.1:8000/health/live` | `run/api.log` |
| `mcp` | 8090 | `servers status mcp` | `run/mcp.log` |
| `dash` | 8771 (Docker 8770) | open `http://127.0.0.1:8771` | `run/dash.log` |

## What to do

| State in `servers status` | Do |
|---|---|
| `stopped` | `servers start NAME` |
| `running`, old code | `servers restart NAME` |
| `ended by itself` | `debug.py logs --server NAME --previous`, then `servers restart NAME` |
| `held by docker` | it serves already: `docker compose ps`; same code `docker compose restart NAME`, new code `docker compose up -d --build --wait` |
| `held by ocr-reader` | another folder serves: ask, then `servers restart NAME --take-over` |
| `held by other` | name the program to the user; never stop it |

## Steps

1. **Act:** run `servers status --json`, then do what the row above says. On exit 1, read the log with the `ocr-debug` skill.
2. **Stop:** when the task ends, run `servers stop`.

## Never

- **Never run** `make server api`, `make server mcp` or `ocr-reader dash` in the foreground. It blocks the session.
- **Never use** `--take-over`, `kill` or `docker compose up --build` without the user's yes. Another session can need that server.
- **Never bind** a host other than `127.0.0.1`.
