---
name: ocr-facts
description: 'Print exact ocr-reader facts (CLI, API, MCP, config, errors, limits, make targets, modules, tests, skills, models) from the live code. Use before any doc, plan or answer that names a flag, route, code or limit.'
argument-hint: '[--section NAME ...]'
allowed-tools: Read, Glob, Grep, Bash(uv run python .claude/skills/ocr-facts/scripts/*)
---

# ocr-facts

One read-only command prints the fact sheet. It writes nothing. It calls no network and no model. It takes less than 5 s.

## Run

```bash
uv run python .claude/skills/ocr-facts/scripts/facts.py                                    # all sections
uv run python .claude/skills/ocr-facts/scripts/facts.py --section errors --section limits  # some sections
uv run python .claude/skills/ocr-facts/scripts/facts.py --list                             # section names
uv run python .claude/skills/ocr-facts/scripts/facts.py --strict                           # exit 1 if a section fails
```

## Sample

```text
$ uv run python .claude/skills/ocr-facts/scripts/facts.py --section errors
## errors

| code | exit_code | http_status | retryable | retry_after_s |
|---|---|---|---|---|
| `model_unavailable` | 5 | 503 | True | 5 |
```

## Sections

| Section | Holds |
|---|---|
| `version` | Package version, `SCHEMA_VERSION`, `CSV_COLUMNS`, `status` values, `DEFAULT_MODEL` |
| `cli` | Every command and sub-command, options with defaults, help line |
| `config` | `ReaderConfig` fields, types, defaults, presets |
| `errors` | `ERROR_SPECS`, `FAULT_GROUPS`, `EXIT_CODES` and `HTTP_STATUS`: code, group, CLI exit code, HTTP status, retryable |
| `api` | FastAPI routes: method, path, endpoint |
| `mcp` | Tools with parameters, resources, resource templates |
| `readers` | Reader modules and the file types `sniff()` returns |
| `limits` | Byte, zip, pixel, row, page, preview, timeout and model-gate limits |
| `make` | Makefile targets and first recipe line |
| `modules` | `src/**/*.py` by line count, with the 350-line limit |
| `tests` | Test files, test functions, pytest markers and addopts |
| `docs` | Markdown files with line counts |
| `skills` | Project skills with their descriptions |
| `models` | The routes of `docs/compliance/models.yaml` with use, host name, model id and recorded digest, and the sidecar socket setting of `compose.yaml` |

## Steps

1. **Run:** use one `--section` for each fact that the task names.
2. **Quote:** copy names, defaults and codes exactly from the output.
3. **Gap:** if a section prints `- error: ...`, read that source by hand.
4. **Mismatch:** if the sheet and the code disagree, trust the code. Report the difference.

## Never

- **Never grep source** for a fact that the sheet prints.
- **Never name** a flag, route, code or limit from memory.
