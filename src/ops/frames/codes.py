from __future__ import annotations

PROTOCOL_MISMATCH = "protocol_mismatch"
FRAME_TOO_LARGE = "file_too_large"
BAD_FRAME = "invalid_request"
BAD_CONFIG = "configuration"

CODES = frozenset({PROTOCOL_MISMATCH, FRAME_TOO_LARGE, BAD_FRAME, BAD_CONFIG})
