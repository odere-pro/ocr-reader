---
description: "Open items of the source tree: the kit gaps that the gates work around, and owner questions."
tags: [todo, src]
timestamp: 2026-12-12T12:00:00Z
---

# TODO: src

**Bottom line:** 10 open items. Remove an item when it is done.

| Item | Why it is open | Who decides |
|---|---|---|
| Release the kit structure lint | `make lint-structure` runs `lint_structure` from the local kit branch `claude/no-free-text-structure-022cb1`. The package pin 3bc1f08 does not have it | owner |
| Tag a kit release with a changelog | The newest kit tag is v0.3.0, and the kit has no `CHANGELOG.md` | owner |
| Skip URL paths in kit link check D4 | `lint_links` D4 takes `/v1/runs` and `../x` as repo paths. `devkit.toml` turns off `paths`, and `docs_check.py` keeps a local D4 | owner |
| Skip placeholders in kit link check D3 | A template command such as `scripts/<script>.py` is a finding. `devkit.toml` skips `templates` | owner |
| Read the commit identity from git config | The kit `commit_lint` needs an email in `devkit.toml`, and pii-scan then flags it. `commit_lint.py` keeps the check | owner |
| Add body rules to the kit commit lint | The kit `commit_lint` does not check `- item` body lines, the body word limit, the subject case or plan ids. `commit_lint.py` keeps them | owner |
| Find unittest asserts in kit lint_tests | TL-04 misses `self.assert*` | owner |
| Count docstrings in the released kit lint_code | The released `lint_code` allows docstrings. `tests/test_no_free_text.py` holds the rule | owner |
| Check comments outside Python in the kit | The kit has no check for comments in a Dockerfile, a Makefile, YAML, TOML, shell or JS. `tests/test_no_free_text.py` holds the rule | owner |
| Decide on the 108 pydantic field descriptions | `Field(description=...)` strings are runtime schema text. The free-text gate keeps them. The owner decides if they move to docs | owner |
