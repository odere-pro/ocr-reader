---
description: "Open items of the docker folder: the sidecar entry point and the prune lists."
tags: [todo, docker]
timestamp: 2026-12-14T20:15:04Z
---

# TODO: docker

**Bottom line:** 2 open items. Remove an item when it is done.

| Item | Why it is open | Who decides |
|---|---|---|
| Prune `adapters/sidecar` from the core image except `wire.py`, and update `SIDECAR_ONLY` in `tests/test_image_shape.py` | `adapters/sidecar_client` imports `adapters/sidecar/wire.py`, so a full prune breaks the core image; `prune.py` prunes whole folders only | card C4 and wiring |
| Give the sidecar target a small `image-sidecar` package group | The sidecar installs the `image-server` group to get `httpx`, so the image is larger than it must be | owner |
