---
# pii-scan: synthetic
name: ocr-git-commit
description: 'Write and lint ocr-reader commit messages (type(scope) subject, item body, no trailers) with the kit lints and the ocr-reader rules, and check a range for plan ids, PII and identity. Use before any git commit or a push.'
argument-hint: '[--file PATH | --range REV..REV] [--root PATH]'
allowed-tools: Read, Write, Glob, Grep, Bash(make dev commit-lint *), Bash(uv run python .claude/skills/ocr-git-commit/*), Bash(git status*), Bash(git diff*), Bash(git add *), Bash(git log*)
---

# ocr-git-commit

Put one logical change in each commit, with a message that the script checks. Stop after you commit, or when the user declines the commit.

## Run

```bash
make dev commit-lint FILE=tmp/commit-msg.txt
make dev commit-lint RANGE=main..HEAD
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
| Checked by | kit `commit_lint` (header, type, scope, 20 words, blank line, trailers, PII); kit `ste_commit` (mood, full stop); `commit_lint.py` (case, items, 40 words, plan ids, identity) |

## Sample

```text
$ make dev commit-lint RANGE=main..HEAD
{"ok": false, "problems": [{"commit": "1a2b3c4", "code": "plan_id", "message": "'R4-8' in the message", "fix": "describe the change, not the plan row"}]}
```

## Steps

1. **Stage:** run `git add <path>` for this one change only.
2. **Write:** write the message to `commit-msg.txt` in `tmp/` with the Write tool.
3. **Lint:** run `make dev commit-lint FILE=...`. Fix each problem as its `fix` says. Run it again.
4. **Commit:** show the message and the files. Run the commit line above only after a yes.
5. **Before a push:** run `make dev commit-lint RANGE=main..HEAD`. Reword or squash until it exits 0.

## Never

- **Never commit** plans, ledgers, handoffs or task lists: `TODO-*.md` or a plan folder. Keep plans outside git.
- **Never name** a plan row (`TODO-2`, `R4-8`, `QA-W6-7-2`) in a message, comment or docstring.
- **Never commit** PII: real names, emails, home paths, national ids. Tests use `19121212-1212`.
- **Never rewrite** pushed history without a bundle backup and the owner's yes.
