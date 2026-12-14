---
description: "Open items of the source tree: the kit gaps that the gates work around, and owner questions."
tags: [todo, src]
timestamp: 2026-12-12T12:00:00Z
---

# TODO: src

**Bottom line:** 12 open items. Remove an item when it is done.

| Item | Why it is open | Who decides |
|---|---|---|
| Tag a kit release with a changelog | The newest kit tag is v0.3.0. The kit `CHANGELOG.md` lists house-rules 0.6.0 as not released, and the pin is commit 703cec2 | owner |
| Skip URL paths in kit link check D4 | `lint_links` D4 and `devkit_context validate` CV-03 take a URL route, a container path and a parent path as repo paths. `devkit.toml` turns off `paths`, `docs_check.py` keeps a local D4, and the docs name such a path as a file in a folder | owner |
| Turn on `[context]` in `devkit.toml` | The kit context lint then wants a context layer table in the root `AGENTS.md`. The table adds 11 lines, and the root `AGENTS.md` then has more than the 40 lines of S5 | owner |
| Move `adapters/no_model.py` into a feature | `models/` is its home, but `models/__init__.py` loads `httpx`, and the worker test refuses it. A lazy `models/__init__.py` or a small feature folder would fix it | owner |
| Decide if `docker/` is a feature folder | `docker/` holds Python scripts, and their tests sit in `tests/`. No `[structure]` root holds it, so the structure lint does not check it | owner |
| Skip placeholders in kit link check D3 | A template command such as `scripts/<script>.py` is a finding. `devkit.toml` skips `templates` | owner |
| Read the commit identity from git config | The kit `commit_lint` needs an email in `devkit.toml`, and pii-scan then flags it. `commit_lint.py` keeps the check | owner |
| Add body rules to the kit commit lint | The kit `commit_lint` does not check `- item` body lines, the body word limit, the subject case or plan ids. `commit_lint.py` keeps them | owner |
| Find unittest asserts in kit lint_tests | TL-04 misses `self.assert*` | owner |
| Check comments outside Python in the kit | The kit has no check for comments in a Dockerfile, a Makefile, YAML, TOML, shell or JS. `tests/test_no_free_text.py` holds the rule | owner |
| Decide on the 108 pydantic field descriptions | `Field(description=...)` strings are runtime schema text. The free-text gate keeps them. The owner decides if they move to docs | owner |
| Support nested roots in the kit structure lint | In `tests = "folder"` mode a folder that is a feature and a root needs `tests/`, and the lint then takes `tests/` for a feature (FS-01). `devkit.toml` uses `tests = "beside"` for the `application/pipeline` root | owner |
