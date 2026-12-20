---
description: "Open items of secure."
tags: [todo, secure]
timestamp: 2026-12-16T12:00:00Z
---

# TODO: secure

**Bottom line:** 1 open item. Remove an item when it is done.

| Item | Why it is open | Who decides |
|---|---|---|
| Move the loopback checks of `src/security.py` to `ops/secure` | Only the sidecar socket check uses `ops/secure`. The app keeps its own loopback checks | owner |
