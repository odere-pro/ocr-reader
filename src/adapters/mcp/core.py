"""FastMCP server factory: tools and resources over the inbound ports.

``server.py`` holds the module-level server for ``mcp dev``; ``serve-mcp`` builds its own with ``build_from_env``.

``DEFAULT_MAX_JOBS`` is the number of tool calls that run service work at once. The SDK checks Host and Origin
by itself only when it binds to loopback, so the server always sets them. A tool call that beats the lifespan,
or a client without one, builds the service once. Shutdown cancels the task, but the service still closes.
"""

from __future__ import annotations

import threading
from collections.abc import AsyncIterator, Callable, Iterable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any

import anyio.to_thread
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import CallToolResult
from pydantic import Field

from adapters.banks.toml_registry import TomlBankRegistry
from adapters.mcp import resources
from adapters.mcp.sandbox import PathSandbox
from adapters.mcp.tools import (
    DEFAULT_PAGE_LIMIT,
    DEFAULT_PREVIEW_ROWS,
    DEFAULT_TIMEOUT_S,
    MAX_PREVIEW_ROWS,
    Service,
    Toolkit,
    guarded,
)
from adapters.recipes import FsRecipeStore, MemoryRecipeStore
from application.ports import BankRegistry, RecipeStore

if TYPE_CHECKING:
    from wiring import ReaderConfig

DEFAULT_MAX_BYTES = 50 * 1024 * 1024
DEFAULT_PORT = 8090
DEFAULT_MAX_JOBS = 4
TRANSPORTS = ("stdio", "streamable-http")

FilePath = Annotated[str | None, Field(description="Statement file under the server's allowed roots.")]
Base64 = Annotated[str | None, Field(description="The file's bytes, base64-encoded (use instead of file_path).")]
Filename = Annotated[str | None, Field(description="File name with extension; picks the format when sending base64.")]


_LOOPBACK_NAMES = ("127.0.0.1", "localhost", "[::1]")
_LOOPBACK_ONLY = TransportSecuritySettings(
    enable_dns_rebinding_protection=True,
    allowed_hosts=[f"{name}:*" for name in _LOOPBACK_NAMES],
    allowed_origins=[f"http://{name}:*" for name in _LOOPBACK_NAMES],
)


def _hosts(peer: str) -> TransportSecuritySettings:
    """``peer``: one more ``host:port`` to be called by, in a container. Pages still come from loopback only."""
    if not peer:
        return _LOOPBACK_ONLY
    return _LOOPBACK_ONLY.model_copy(update={"allowed_hosts": [*_LOOPBACK_ONLY.allowed_hosts, peer]})


class _Holder:
    """The one service: given, or built by ``factory`` at startup and closed at shutdown."""

    def __init__(self, service: Service | None, factory: Callable[[], Service] | None) -> None:
        self.service, self.factory, self._lock = service, factory, threading.Lock()
        self.owned = False

    def get(self) -> Service:
        with self._lock:
            if self.service is None:
                if self.factory is None:
                    raise RuntimeError("no service configured")
                self.service, self.owned = self.factory(), True
            return self.service

    def close(self) -> None:
        closer = getattr(self.service, "close", None) if self.owned else None
        if closer is not None:
            closer()


def _lifespan(holder: _Holder) -> Callable[[FastMCP], Any]:
    @asynccontextmanager
    async def lifespan(_: FastMCP) -> AsyncIterator[None]:
        if holder.service is None:
            await anyio.to_thread.run_sync(holder.get)
        try:
            yield
        finally:
            with anyio.CancelScope(shield=True):
                await anyio.to_thread.run_sync(holder.close)

    return lifespan


def _register_tools(mcp: FastMCP, kit: Toolkit) -> None:
    @mcp.tool()
    @guarded
    async def inspect_statement(
        file_path: FilePath = None, content_base64: Base64 = None, filename: Filename = None
    ) -> CallToolResult:
        """Pre-flight check, no model calls: file format, pages or sheets, bank match and detected headers."""
        return await kit.inspect(file_path, content_base64, filename)  # type: ignore[return-value]

    @mcp.tool()
    @guarded
    async def parse_statement(
        file_path: FilePath = None,
        content_base64: Base64 = None,
        filename: Filename = None,
        preview_rows: Annotated[int, Field(description=f"Rows to include, at most {MAX_PREVIEW_ROWS}.")] = (
            DEFAULT_PREVIEW_ROWS
        ),
        use_agents: Annotated[bool, Field(description="False = rules only, never call the text model.")] = True,
        pages: Annotated[str | None, Field(description='PDF pages to read, e.g. "1-3".')] = None,
        day_first: Annotated[bool, Field(description="Read 03/04 as 3 April when nothing else decides.")] = True,
        default_currency: Annotated[
            str | None, Field(description="Currency code for rows without one, e.g. SEK.")
        ] = None,
        timeout_s: Annotated[
            float | None, Field(description=f"Whole-job time limit in seconds, over 0; default {DEFAULT_TIMEOUT_S}.")
        ] = None,
        use_cache: Annotated[bool, Field(description="Return the stored result of the same file and options.")] = False,
    ) -> CallToolResult:
        """Parse a statement: run id, status, bank, account, period, balances, balance check, warnings, artifact
        names and a bounded preview of the transactions (page the rest with get_statement_transactions)."""
        return await kit.parse(  # type: ignore[return-value]
            file_path, content_base64, filename, preview_rows, use_agents=use_agents, pages=pages, day_first=day_first,
            default_currency=default_currency, timeout_s=timeout_s, use_cache=use_cache,
        )  # fmt: skip

    @mcp.tool()
    @guarded
    async def get_statement_transactions(
        job_id: str,
        offset: int = 0,
        limit: int = DEFAULT_PAGE_LIMIT,
        min_amount: Annotated[str | float | None, Field(description="Signed amount >= this.")] = None,
        max_amount: Annotated[str | float | None, Field(description="Signed amount <= this.")] = None,
        search_text: Annotated[str | None, Field(description="Case-insensitive text in description/reference.")] = None,
        needs_review_only: Annotated[bool, Field(description="Only rows whose balance check did not pass.")] = False,
    ) -> CallToolResult:
        """A page of a parsed job's transactions, optionally filtered by amount range, text or rows needing review."""
        return await kit.transactions(job_id, offset, limit, min_amount, max_amount, search_text, needs_review_only)  # type: ignore[return-value]

    @mcp.tool()
    @guarded
    async def validate_statement_csv(csv_text: str, default_currency: str | None = None) -> CallToolResult:
        """Deterministic balance-chain, date and schema checks over CSV text (standard or bank-header columns)."""
        return await kit.validate(csv_text, default_currency)  # type: ignore[return-value]


def _register_resources(
    mcp: FastMCP, holder: _Holder, registry: BankRegistry, recipes: RecipeStore, runs: resources.RunDb
) -> None:
    @mcp.resource("ocr-reader://banks", mime_type="application/json")
    @resources.guarded
    def banks_resource() -> str:
        """Registered banks: country, BICs, names and known CSV headers."""
        return resources.banks_json(registry)

    @mcp.resource("ocr-reader://recipes", mime_type="application/json")
    @resources.guarded
    def recipes_resource() -> str:
        """Built-in and learned recipes: id, origin, bank, kind, columns. Column labels are untrusted document text."""
        return resources.recipes_json(recipes)

    @mcp.resource("ocr-reader://runs/recent", mime_type="application/json")
    @resources.guarded
    def recent_runs_resource() -> str:
        """The last 20 runs with the straight-through rate of that window."""
        return runs.recent_json()

    @mcp.resource("ocr-reader://runs/{run_id}/metadata", mime_type="application/json")
    @resources.guarded
    def run_metadata_resource(run_id: str) -> str:
        """Full ProcessMetadata of one run, for debugging."""
        return resources.run_metadata_json(holder.get(), run_id)

    @mcp.resource("ocr-reader://jobs/{job_id}/metadata", mime_type="application/json")
    @resources.guarded
    def job_metadata_resource(job_id: str) -> str:
        """Full ProcessMetadata of the latest run of a job."""
        return runs.job_metadata_json(job_id)


def create_server(
    service: Service | None = None,
    *,
    service_factory: Callable[[], Service] | None = None,
    allowed_roots: Iterable[Path | str] = (),
    banks: BankRegistry | None = None,
    recipes: RecipeStore | None = None,
    run_db: Path | None = None,
    max_bytes: int = DEFAULT_MAX_BYTES,
    max_concurrent_jobs: int = DEFAULT_MAX_JOBS,
    host: str = "127.0.0.1",
    port: int = DEFAULT_PORT,
    peer: str = "",
) -> FastMCP:
    holder = _Holder(service, service_factory)
    kit = Toolkit(holder.get, PathSandbox(allowed_roots), max_bytes, anyio.CapacityLimiter(max_concurrent_jobs))
    registry = banks or TomlBankRegistry()
    recipe_store = recipes if recipes is not None else MemoryRecipeStore(include_builtin=True)
    runs = resources.RunDb(run_db)

    mcp = FastMCP(
        "ocr-reader",
        instructions="Read bank statements (PDF, photo, CSV, XLSX, MT940, OFX, CAMT.053) into standard transactions."
        " Start with inspect_statement, then parse_statement; page through rows with get_statement_transactions.",
        host=host,
        port=port,
        lifespan=_lifespan(holder),
        transport_security=_hosts(peer),
    )
    _register_tools(mcp, kit)
    _register_resources(mcp, holder, registry, recipe_store, runs)
    return mcp


def run_server(server: FastMCP, transport: str) -> None:
    """Serve on ``stdio`` (local agents) or ``streamable-http`` (``/mcp`` on the server's host and port)."""
    if transport not in TRANSPORTS:
        raise ValueError(f"transport must be one of {', '.join(TRANSPORTS)}")
    server.run(transport)  # type: ignore[arg-type]


def build_from_env(config_path: str | None, roots: Iterable[Path | str], **kwargs: Any) -> FastMCP:
    """Server over the default wiring: ``ReaderConfig`` from ``config_path`` (default settings if None).

    The process is the server's own, so the offline guard is on unless the config sets ``offline_guard``."""
    from wiring import ReaderConfig

    cfg = ReaderConfig.from_toml(config_path) if config_path else ReaderConfig()
    if "offline_guard" not in cfg.model_fields_set:
        cfg = cfg.model_copy(update={"offline_guard": True})
    return server_for(cfg, roots, **kwargs)


def server_for(cfg: ReaderConfig, roots: Iterable[Path | str], **kwargs: Any) -> FastMCP:
    from wiring import build_service

    return create_server(
        service_factory=lambda: build_service(cfg),  # type: ignore[return-value]
        allowed_roots=roots,
        banks=TomlBankRegistry(*cfg.extra_bank_registries),
        recipes=FsRecipeStore(cfg.recipes_dir.expanduser()),
        run_db=(cfg.run_db or cfg.out_dir / "ocr-reader.db") if cfg.record_runs else None,
        max_bytes=cfg.max_bytes,
        **kwargs,
    )
