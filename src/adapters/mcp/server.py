"""FastMCP server: tools and resources over the inbound ports.

``uv run mcp dev src/adapters/mcp/server.py`` opens the MCP Inspector on the module-level ``mcp`` object.
The service is built when the server starts (lifespan) from ``OCR_READER_CONFIG`` (TOML, default settings if unset);
``OCR_READER_MCP_ROOTS`` (``os.pathsep``-separated folders) are the ``allowed_roots`` for ``file_path`` inputs. With no
roots, only ``content_base64`` is accepted.

``mcp dev`` finds the server object under the name ``server`` or ``mcp``.
"""

from __future__ import annotations

import os

from adapters.mcp.core import MAX_PREVIEW_ROWS, build_from_env, create_server, run_server

__all__ = ["MAX_PREVIEW_ROWS", "create_server", "mcp", "run_server", "server"]


def roots_from_env() -> list[str]:
    return [p for p in os.environ.get("OCR_READER_MCP_ROOTS", "").split(os.pathsep) if p]


mcp = build_from_env(os.environ.get("OCR_READER_CONFIG"), roots_from_env())
server = mcp

if __name__ == "__main__":
    run_server(mcp, os.environ.get("OCR_READER_MCP_TRANSPORT", "stdio"))
