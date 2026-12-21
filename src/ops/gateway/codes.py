from __future__ import annotations

ROUTE_REFUSED = "model_route_refused"
KEY_MISSING = "model_key_missing"
TIMEOUT = "timeout"
MODEL_ERROR = "model_error"
MODEL_UNAVAILABLE = "model_unavailable"
BAD_CONFIG = "configuration"

CODES = frozenset({ROUTE_REFUSED, KEY_MISSING, TIMEOUT, MODEL_ERROR, MODEL_UNAVAILABLE, BAD_CONFIG})
