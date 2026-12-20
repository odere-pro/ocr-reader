---
description: "Open items of the docker folder: the sidecar entry point and the prune lists."
tags: [todo, docker]
timestamp: 2026-12-14T20:15:04Z
---

# TODO: docker

**Bottom line:** 2 open items. Remove an item when it is done.

| Item | Why it is open | Who decides |
|---|---|---|
| Add `adapters/sidecar` to the core prune list in `Dockerfile` and to `SIDECAR_ONLY` in `tests/test_image_shape.py` | The folder does not exist yet, and `prune.py` stops on a folder that does not exist | card C2 and wiring |
| Give the sidecar target a small `image-sidecar` package group | The sidecar installs the `image-server` group to get `httpx`, so the image is larger than it must be | owner |
