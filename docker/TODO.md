---
description: "Open items of the docker folder: the sidecar package group and the runs that the dashboard does not show."
tags: [todo, docker]
timestamp: 2026-12-14T20:15:04Z
---

# TODO: docker

**Bottom line:** 2 open items. Remove an item when it is done.

| Item | Why it is open | Who decides |
|---|---|---|
| Give the sidecar target a small `image-sidecar` package group | The sidecar installs the `image-server` group to get `httpx`, so the image is larger than it must be | owner |
| Show the runs of the sidecar on the dashboard | The sidecar writes runs to the volume `sidecar-runs`, and `dash` reads the volume `runs`. The dashboard reads SQLite and not `RunLookup`, so a socket mount does not help. A read-only mount of `sidecar-runs` at `/data` does not help either: `dash` writes its server logs, its health notes and its cancel requests to that file | owner |
