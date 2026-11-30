# Claude Code hooks

Two hooks run in every Claude Code session on this repo. Both fail open: a broken hook never blocks work.

## Get started

```bash
uv run pytest .claude/hooks -q
uv run pytest .claude/hooks -v
```

- **Spec:** `-v` prints one line per case, in plain words.
- **Check by hand:** run `claude --debug`, edit a `.py` file, then look for the `Hooks:` line in the debug log.

## Hooks

| Hook | Event and matcher | Answers | Fails | Error codes | Timeout | Spec |
|---|---|---|---|---|---|---|
| `post_edit_ruff.py` | `PostToolUse` on `Edit\|Write` | silent | open (exit 1) | `unreadable-input`, `tool-missing`, `tool-timeout`, `python-too-old`, `internal-error` | 10 s | `post_edit_ruff_test.py` |
| `stop_check.py` | `Stop` | block | open (exit 1) | `unreadable-input`, `tool-failed`, `tool-missing`, `tool-timeout`, `python-too-old`, `internal-error` | 10 s | `stop_check_test.py` |

- **`post_edit_ruff.py`:** runs `ruff check --fix` and `ruff format` on the one `.py` file Claude wrote. It skips any path outside the project, and `F401` is never auto-fixed.
- **`stop_check.py`:** runs `ruff check` on the `.py` files that git lists as changed or untracked. It blocks once with ruff's lines, then lets Claude stop. It never runs tests.
- **Project only:** the root is `CLAUDE_PROJECT_DIR`. If it is unset, or the session's `cwd` is outside it, both hooks stay silent.
- **No-op cases:** non-Python files, other tools, a missing ruff and a missing git stay silent.
- **Backstop only:** a hook is not a security boundary. Secrets stay behind the deny rules in `.claude/settings.json`.
- **Deny rule scope:** they bind the `Read` and `Edit` tools, not programs that Bash starts. Raw uploads are covered under `out/` only.

## Folder

```text
hooks/
  hook_io.py                 # shared edge: read event, render answer, report failure, run tools
  post_edit_ruff.py          # PostToolUse formatter
  stop_check.py              # Stop lint check
  *_test.py                  # one spec per hook, plus the folder checks in hook_io_test.py
  testing/hook_cases.py      # runs a hook as a process and prints each case as a spec line
  testing/tools.py           # finds ruff and git for the tests
```

## Rules

- **Shape:** pure `decide`, `answer` for all I/O, `run` for every failure. Copy an existing hook.
- **Stdlib only:** hook scripts import nothing outside the standard library and `hook_io`.
- **Find tools:** ruff only from the project's `.venv/bin/`, git only from `PATH`. Never `uv run` on the silent path.
- **Run nothing planted:** git gets `-c core.fsmonitor=false -c core.hooksPath=/dev/null`. Ruff reads no settings above the project.
- **New hook:** copy a script, add its `_test.py`, register it once in `.claude/settings.json` in exec form, add a row above.
- **Debug:** set `HOOK_DEBUG=1` to keep a private traceback file after a failure.
