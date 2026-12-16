---
description: "Frames: the versioned frame protocol between two processes, with fixed byte vectors."
tags: [agents, frames]
timestamp: 2026-12-16T12:00:00Z
---

# frames

**Bottom line:** one frame is a 4-byte length, a JSON header and a payload. The header holds `version` and `size`. A frame of an unknown version gives `protocol_mismatch`.

## Why

Two processes must agree on the bytes. A mismatch must stop at the first frame with a stable code, not as a wrong parse.

## How

| File | What it holds |
|---|---|
| `frames.py` | `Frame`, `encode`, `decode`, `read_frame` and `write_frame` |
| `config.py` | `FramesConfig`: the version and the header and payload limits |
| `codes.py` | The code strings of `frames` |
| `errors.py` | `FrameError` with its code in `code` |
| `ports.py` | `ByteSource` and `ByteSink` |
| `fakes.py` | `FakeStream`: one fake for both ports |

- **Bytes:** the length is big-endian. The header is compact JSON with sorted keys. `tests/fixtures/frame_vectors.json` at the repo root holds fixed byte vectors. It sits there because the privacy scan treats that folder as synthetic data. A change of the bytes breaks `src/ops/frames/tests/test_frames.py`.
- **Codes:** a header or a payload over its limit gives `file_too_large`. A bad header or a short stream gives `invalid_request`.
- **Contract:** `src/ops/frames/tests/test_stream_contract.py` runs the same checks on `FakeStream` and on a socket pair.
- **Run:** `uv run pytest src/ops/frames`.
- **Open items:** [TODO.md](TODO.md).

### Reuse in another project

1. Put the folder `src/ops/frames/` in `ops/frames/` in the other project. It needs no third-party library.
2. Make the configuration: `FramesConfig.from_mapping({"version": 1, "max_header_bytes": 65536})`.
3. Map the codes of `codes.py` to the codes of the other project.
