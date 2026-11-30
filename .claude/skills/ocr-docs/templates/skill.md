---
name: ocr-<name>
description: '<What it does, 250 characters at most>. Use when <the words people say>.'
argument-hint: '[<args>]'
allowed-tools: Read, Glob, Grep, Bash(uv run python .claude/skills/ocr-<name>/scripts/*)
---

# ocr-<name>

<One line: what it does.>

## Run

```bash
uv run python .claude/skills/ocr-<name>/scripts/<script>.py <args>   # <what it prints>
```

## Sample

```text
<real output from a run, trimmed>
```

## Steps

1. **<Verb>:** <one fixed step>.

## Never

- **Never <verb>** <the one thing that breaks it>.
