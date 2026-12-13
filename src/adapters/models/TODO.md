---
description: "Open items of models."
tags: [todo, models]
timestamp: 2026-12-12T12:00:00Z
---

# TODO: models

**Bottom line:** 3 open items. Remove an item when it is done.

| Item | Why it is open | Who decides |
|---|---|---|
| Mask text before each model call | regcheck GDPR-03 FAIL: `devkit.toml` sets no `[regcheck] gateway_client`. The kit check does not fit a local-only model route | owner |
| Add the accuracy eval files | regcheck AIA-03 FAIL: `eval/cases.yaml` and `eval/thresholds.yaml` do not exist. Only the owner writes eval files | owner |
| Add an injection eval case | regcheck OWASP-03 FAIL: no eval case has the tag `injection`. Only the owner writes eval files | owner |
