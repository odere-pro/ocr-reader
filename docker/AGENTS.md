---
description: "Docker: the build helpers, the worker start scripts, the inspector supervisor and the image test."
tags: [agents, docker]
timestamp: 2026-12-14T20:15:04Z
---

# docker

**Bottom line:** this folder holds the files that the images and the host use around the containers. It is not a feature of `src/`, and `tests/test_feature_folders.py` checks its folder docs.

## Why

The images run the code of `src/` without a change. The build, start and test files of the containers stay out of the source tree ([ADR 0010](../docs/adr/0010-out-of-process-reader.md), [ADR 0012](../docs/adr/0012-dashboard-actions-and-inspector.md)).

## How

| File | What it holds |
|---|---|
| `prune.py` | The `Dockerfile` runs it to remove unused standard library, Pillow and package files from an image. A folder written as `folder:a.py,b.py` keeps `__init__.py` and the named files |
| `run-worker.sh` | Starts the worker image with every flag: no network, read-only, no privileges |
| `run-worker-logged.py` | Starts `run-worker.sh` and sends the metadata of each reply to the API |
| `inspector/supervisor.mjs` | Starts and stops the MCP Inspector from a control file |
| `image_test.py` | Tests the built images and the running stack. `make image test` runs it, outside `make check` |

- **Tests:** `tests/test_worker_logged.py` tests `run-worker-logged.py`. `tests/test_image_shape.py` reads the `Dockerfile` and `compose.yaml` in `make check` ([ADR 0015](../docs/adr/0015-sidecar-image-for-operations.md)). `image_test.py` needs Docker.
- **Docs:** [docs/container.md](../docs/container.md).
- **Open items:** [TODO.md](TODO.md).
