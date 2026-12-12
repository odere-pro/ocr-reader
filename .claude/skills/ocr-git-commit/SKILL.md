---
# pii-scan: synthetic
name: ocr-git-commit
description: 'Write and lint ocr-reader commit messages (type(scope) subject, item body, no trailers) and check a commit range for plan ids, PII and the configured identity. Use before any git commit, or to check history before a push.'
argument-hint: '[--file PATH | --range REV..REV] [--root PATH]'
allowed-tools: Read, Write, Glob, Grep, Bash(uv run python .claude/skills/ocr-git-commit/*), Bash(git status*), Bash(git diff*), Bash(git add *), Bash(git log*)
---

# ocr-git-commit

One logical change per commit, with a message the script checks. Stop when the commit is made or declined.

## Run

```bash
uv run python .claude/skills/ocr-git-commit/scripts/commit_lint.py --file tmp/commit-msg.txt
uv run python .claude/skills/ocr-git-commit/scripts/commit_lint.py --range main..HEAD
git commit -S -F tmp/commit-msg.txt
```

## Message

```text
feat(readers): read MT940 bank files

- one reader module with tests
- route bank files by content
```

| Part | Rule |
|---|---|
| Header | `type(scope): subject`; type is `feat`, `fix`, `docs`, `refactor`, `test`, `chore`, `build`, `ci`, `perf` or `revert` |
| Scope | the area in lower case: `readers`, `api`, `mcp`, `models`, `pipeline`, `docs`, `skills`, `deps` |
| Subject | lower-case imperative, 20 words or fewer, no final period |
| Body | a blank line, then `- item` lines, 40 words in all |
| Trailers | none: no `Co-Authored-By`, no `Signed-off-by` |
| Identity | author and committer match `git config user.name` and `user.email`; sign with `-S` |

## Sample

```text
$ uv run python .claude/skills/ocr-git-commit/scripts/commit_lint.py --range main..HEAD
{"ok": false, "problems": [{"commit": "1a2b3c4", "code": "plan_id", "message": "'R4-8' in the message", "fix": "describe the change, not the plan row"}]}
```

## Steps

1. **Stage:** `git add <path>` for this one change only.
2. **Write:** the message to `tmp/commit-msg.txt` with the Write tool.
3. **Lint:** run `--file`; fix each problem by its `fix`, rerun.
4. **Commit:** show the message and files; run the commit line above only after a yes.
5. **Before a push:** run `--range main..HEAD`; reword or squash until `ok` is true.

## Never

- **Never commit** plans, ledgers, handoffs or task lists: `TODO-*.md` or a plan folder. Keep plans outside git.
- **Never name** a plan row (`TODO-2`, `R4-8`, `QA-W6-7-2`) in a message, comment or docstring.
- **Never commit** PII: real names, emails, home paths, national ids. Tests use `19121212-1212`.
- **Never rewrite** pushed history without a bundle backup and the owner's yes.
