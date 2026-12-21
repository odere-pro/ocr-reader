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
    if not peer:
        return _LOOPBACK_ONLY
    return _LOOPBACK_ONLY.model_copy(update={"allowed_hosts": [*_LOOPBACK_ONLY.allowed_hosts, peer]})


class _Holder:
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
    @mcp.tool(
        description=("Pre-flight check, no model calls: file format, pages or sheets, bank match and detected headers.")
    )
    @guarded
    async def inspect_statement(
        file_path: FilePath = None, content_base64: Base64 = None, filename: Filename = None
    ) -> CallToolResult:
        return await kit.inspect(file_path, content_base64, filename)  # type: ignore[return-value]

    @mcp.tool(
        description=(
            "Parse a statement: run id, status, bank, account, period, balances, balance check, warnings, "
            "artifact\n"
            "        names and a bounded preview of the transactions (page the rest with "
            "get_statement_transactions)."
        )
    )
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
        return await kit.parse(  # type: ignore[return-value]
            file_path, content_base64, filename, preview_rows, use_agents=use_agents, pages=pages, day_first=day_first,
            default_currency=default_currency, timeout_s=timeout_s, use_cache=use_cache,
        )  # fmt: skip

    @mcp.tool(
        description=(
            "A page of a parsed job's transactions, optionally filtered by amount range, text or rows needing review."
        )
    )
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
        return await kit.transactions(job_id, offset, limit, min_amount, max_amount, search_text, needs_review_only)  # type: ignore[return-value]

    @mcp.tool(
        description=(
            "Deterministic balance-chain, date and schema checks over CSV text (standard or bank-header columns)."
        )
    )
    @guarded
    async def validate_statement_csv(csv_text: str, default_currency: str | None = None) -> CallToolResult:
        return await kit.validate(csv_text, default_currency)  # type: ignore[return-value]


def _register_resources(
    mcp: FastMCP,
    holder: _Holder,
    registry: BankRegistry,
    recipes: RecipeStore,
    runs: resources.RunDb,
    views: resources.Views,
) -> None:
    @mcp.resource(
        "ocr-reader://banks",
        mime_type="application/json",
        description="Registered banks: country, BICs, names and known CSV headers.",
    )
    @resources.guarded
    def banks_resource() -> str:
        return resources.banks_json(registry)

    @mcp.resource(
        "ocr-reader://recipes",
        mime_type="application/json",
        description=(
            "Built-in and learned recipes: id, origin, bank, kind, columns. Column labels are untrusted document text."
        ),
    )
    @resources.guarded
    def recipes_resource() -> str:
        return resources.recipes_json(recipes, views)

    @mcp.resource(
        "ocr-reader://models",
        mime_type="application/json",
        description="Model routes: name, route, use, host name, model id and whether a digest is recorded.",
    )
    @resources.guarded
    def models_resource() -> str:
        return resources.models_json()

    @mcp.resource(
        "ocr-reader://runs/recent",
        mime_type="application/json",
        description="The last 20 runs with the straight-through rate of that window.",
    )
    @resources.guarded
    def recent_runs_resource() -> str:
        return runs.recent_json()

    @mcp.resource(
        "ocr-reader://runs/{run_id}/metadata",
        mime_type="application/json",
        description="Full ProcessMetadata of one run, for debugging.",
    )
    @resources.guarded
    def run_metadata_resource(run_id: str) -> str:
        return resources.run_metadata_json(holder.get(), run_id, views)

    @mcp.resource(
        "ocr-reader://jobs/{job_id}/metadata",
        mime_type="application/json",
        description="Full ProcessMetadata of the latest run of a job.",
    )
    @resources.guarded
    def job_metadata_resource(job_id: str) -> str:
        return runs.job_metadata_json(job_id)


def _views() -> resources.Views:
    from wiring import build_views

    return build_views()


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
    views: resources.Views | None = None,
) -> FastMCP:
    holder = _Holder(service, service_factory)
    surface = views if views is not None else _views()
    kit = Toolkit(
        holder.get, PathSandbox(allowed_roots), max_bytes, anyio.CapacityLimiter(max_concurrent_jobs), views=surface
    )
    registry = banks or TomlBankRegistry()
    recipe_store = recipes if recipes is not None else MemoryRecipeStore(include_builtin=True)
    runs = resources.RunDb(run_db, surface)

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
    _register_resources(mcp, holder, registry, recipe_store, runs, surface)
    return mcp


def run_server(server: FastMCP, transport: str) -> None:
    if transport not in TRANSPORTS:
        raise ValueError(f"transport must be one of {', '.join(TRANSPORTS)}")
    server.run(transport)  # type: ignore[arg-type]


def build_from_env(
    config_path: str | None, roots: Iterable[Path | str], *, sidecar_socket: Path | None = None, **kwargs: Any
) -> FastMCP:
    from wiring import ReaderConfig

    socket = sidecar_socket
    cfg = (
        ReaderConfig.from_toml(config_path, sidecar_socket=socket)
        if config_path
        else ReaderConfig(sidecar_socket=socket)
    )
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
