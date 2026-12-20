from __future__ import annotations

import os

from adapters.mcp.core import MAX_PREVIEW_ROWS, build_from_env, create_server, run_server
from wiring import sidecar_socket_from

__all__ = ["MAX_PREVIEW_ROWS", "create_server", "mcp", "run_server", "server"]


def roots_from_env() -> list[str]:
    return [p for p in os.environ.get("OCR_READER_MCP_ROOTS", "").split(os.pathsep) if p]


mcp = build_from_env(
    os.environ.get("OCR_READER_CONFIG"), roots_from_env(), sidecar_socket=sidecar_socket_from(os.environ)
)
server = mcp

if __name__ == "__main__":
    run_server(mcp, os.environ.get("OCR_READER_MCP_TRANSPORT", "stdio"))
