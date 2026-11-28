# AGENTS.md: Adapters Layer (`src/adapters`)

Files, models, protocols and storage. Rules in [ADR 0002](../../docs/adr/0002-ports-and-adapters.md), [ADR 0004](../../docs/adr/0004-local-only-security.md) and [ADR 0006](../../docs/adr/0006-one-service-three-interfaces.md).

## Rules
- **No cross-interface imports:** `cli/`, `api/`, `mcp/` and `worker/` never import each other at module level. Only `cli/` may import a sibling, inside a function (`serve-mcp`). They call the inbound ports that `wiring.py` builds.
- **Container entry point:** only `container/run.py` starts `api`, `mcp` and `dashboard`, each inside a function.
- **Shared store:** `cli`, `mcp`, `dashboard` and `container` read runs through `telemetry/`.
- **Sniff bytes, not names (`readers/detect.py`):** `sniff()` decides the file type. Never trust an extension, for example an `.xls` that is an HTML table.
- **Input limits (`readers/`):**
  - Reject a ZIP over 100 MB unpacked (`MAX_UNZIPPED`), over 2000 entries, or over a 100x ratio, before reading `.xlsx` or `.ods`.
  - Parse XML only after `defusedxml.defuse_stdlib()` (`wiring.py`, `cli/app.py`).
  - Drop hidden and non-content HTML elements before reading a table.
  - Set `Image.MAX_IMAGE_PIXELS = 40_000_000` and call `ImageOps.exif_transpose()` on photos.
  - Render a PDF page only on demand. Never rasterise a digital PDF whose tables pass.
- **Model clients (`models/`):**
  - Keep `trust_env=False` and `follow_redirects=False` on the `httpx.Client` (`models/http.py`).
  - Gate calls with `_ModelGate` (`models/local.py`), limit `max_concurrent_model_calls = 1`. A waiting call stops on cancel or deadline (`application/job_scope.py`).
- **MCP (`mcp/`):**
  - Run `make dev-mcp` after any change to `mcp/server.py`.
  - Cap previews at `MAX_PREVIEW_ROWS = 100` and page rows by `job_id`.
  - Accept file paths only inside `PathSandbox` roots (`--root`).
- **Storage and telemetry:**
  - Write artifacts to a temp file, then `os.replace` (`store/fs.py`).
  - Open SQLite with `PRAGMA journal_mode = WAL` and `busy_timeout = 5000` (`telemetry/schema.py`).
- **Recipes:** learned recipes live in `recipes_dir` (`~/.ocr-reader/recipes`, `wiring.ReaderConfig`). `recipes/` holds the store code and `recipes/builtin/`.
- **Format-specific prompts (`models/prompts.py`):** keep separate prompts for `VISION_SCAN`, `PHOTO`, `DIGITAL_HYBRID` and `BALANCE_REPAIR`.
