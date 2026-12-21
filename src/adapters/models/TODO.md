---
description: "Open items of models."
tags: [todo, models]
timestamp: 2026-12-12T12:00:00Z
---

# TODO: models

**Bottom line:** 3 open items. Remove an item when it is done.

| Item | Why it is open | Who decides |
|---|---|---|
| Refuse PII on the vision path | The gateway refuses PII on text calls only. A vision call sends the page image and the unmasked PDF text layer, which the model uses to confirm digits. Masking the text layer can lower accuracy and needs a `make test model` run | owner |
| Add the accuracy eval files | regcheck AIA-03 FAIL: `eval/cases.yaml` and `eval/thresholds.yaml` do not exist. Only the owner writes eval files | owner |
| Add an injection eval case | regcheck OWASP-03 FAIL: no eval case has the tag `injection`. Only the owner writes eval files | owner |
