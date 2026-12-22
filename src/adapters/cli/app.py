from __future__ import annotations

import contextlib
import logging
import os
import signal
import sqlite3
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import urlparse

import defusedxml
import typer
from rich.markup import escape
from rich.table import Table as RichTable

from adapters.cli import offline, parsing, serve, servers, share
from adapters.cli.exits import exit_code_for
from adapters.cli.options import ConfigOpt, M1Opt, OutOpt, console, read_truth
from adapters.cli.options import load_config as _config
from security import NetworkBlockedError, install_network_guard, is_loopback_host, require_loopback_url

app = typer.Typer(
    no_args_is_help=True,
    add_completion=False,
    help="Bank-statement reader. Nothing leaves this machine.",
)


@app.callback()
def _secure() -> None:
    os.umask(0o077)
    install_network_guard()
    defusedxml.defuse_stdlib()  # type: ignore


app.registered_commands += parsing.cli.registered_commands
app.registered_commands += share.cli.registered_commands


@app.command(
    help=(
        "Rebuild a job's report offline from its saved model I/O: (hand-edited) debug/page-NNN.md for "
        "the vision\n"
        "model and debug/agent-NN.json for bank identification and recipe drafting. Nothing is learned."
    )
)
def rebuild(
    job_dir: Annotated[Path, typer.Argument(exists=True, file_okay=False, help="A job folder, e.g. out/<job_id>.")],
    out: OutOpt = Path("out"),
    expected: Annotated[Path | None, typer.Option(help="Ground-truth CSV (standard schema) → accuracy.")] = None,
    config: ConfigOpt = None,
) -> None:
    from adapters.models.replay import ReplayLanguageModel, ReplayOCR
    from adapters.store.fs import RebuildStore
    from ocr_reader import ParseOptions, ParseRequest, build_service

    raw = sorted(p for p in (job_dir / "raw").glob("*") if not p.name.startswith("."))
    if not raw:
        console.print(
            f'[red]{job_dir} kept no raw file (see keep_files):[/] parse the file again with keep_files = "always"'
        )
        raise typer.Exit(1)
    replay, agents = ReplayOCR.from_job(job_dir), ReplayLanguageModel.from_job(job_dir)
    cfg = _config(config, out_dir=out, ocr_retries=False, offline_guard=True, keep_files="always")
    options = ParseOptions(
        force_ocr=bool(replay.pages),
        use_agents=bool(agents.calls),
        learn_recipes=False,
        use_cache=False,
        expected_csv_text=read_truth(expected),
    )
    with build_service(cfg, store=RebuildStore(cfg.out_dir, job_dir), ocr=replay, llm=agents) as service:
        r = service.parse(ParseRequest(path=raw[0], options=options, interface="cli"))
    q = r.metadata.quality
    console.print(
        f"{raw[0].name}: {r.metadata.status} rows={q.rows} balance={q.balance_check.pass_rate} "
        f"accuracy={q.accuracy} → {r.artifacts.get('csv')}"
    )
    if r.metadata.status == "failed":
        raise typer.Exit(exit_code_for(r.metadata.error_code))


def _print_build(client: Any, model: str, *, evaluated: bool) -> None:
    from application.ports.settings import DEFAULT_MODEL

    build = client.build(model)
    verdict = build.verdict(default_model=model in (DEFAULT_MODEL, DEFAULT_MODEL.removesuffix(":latest")))
    mark, text = {
        "evaluated": ("[green]✓[/]", f"{build}, the evaluated build"),
        "ok": ("[green]✓[/]", f"{build}"),
        "rejected": ("[yellow]![/]", f"{build} is the build the benchmark rejected; see Install in docs/models.md"),
        "unmeasured": ("[yellow]![/]", f"{build} is not the measured build; see Install in docs/models.md"),
        "unknown": ("[yellow]?[/]", "unknown (the server does not say)"),
    }["evaluated" if evaluated and verdict != "unknown" else verdict]
    console.print(f"{mark} build of {escape(model)}: {escape(text)}")


def _eval_record(cfg: Any, client: Any) -> tuple[bool, str]:
    from adapters.models.digest import evaluated_digests
    from domain.kernel.errors import ModelNotEvaluated

    guard = evaluated_digests(cfg, client)
    if guard is None:
        return True, f"eval record: not needed for {cfg.provider}"
    try:
        guard.check(cfg.model)
    except ModelNotEvaluated:
        return False, (
            f"eval record: the installed build of {cfg.model} has none, so parse refuses scans and photos; "
            "see Digest check in docs/models.md"
        )
    return True, f"eval record: the installed build of {cfg.model} is the evaluated one"


def _recipes_ok(cfg: Any) -> bool:
    from adapters.recipes import FsRecipeStore

    broken = _replay_all(FsRecipeStore(cfg.recipes_dir.expanduser()))
    text = f"recipes: {len(broken)} regression sample(s) fail" if broken else "recipes: every sample replays"
    console.print(f"[{'red' if broken else 'green'}]{'✗' if broken else '✓'}[/] {text}")
    return not broken


@app.command(
    help=("Check the model server is local, reachable, and has the model; replay every recipe's regression sample.")
)
def doctor(config: ConfigOpt = None, m1: M1Opt = False) -> None:
    from adapters.models import DEFAULT_URLS, ProviderError, make_client

    cfg = _config(config, m1)
    if cfg.provider == "none":
        console.print("[green]✓[/] no model (provider none): scans and photos are not read")
        raise typer.Exit(0 if _recipes_ok(cfg) else 1)
    url = cfg.base_url or DEFAULT_URLS[cfg.provider]
    ok = True

    def line(good: bool, msg: str) -> None:
        nonlocal ok
        ok &= good
        console.print(f"[{'green' if good else 'red'}]{'✓' if good else '✗'}[/] {msg}")

    try:
        require_loopback_url(url)
        line(True, f"endpoint {url} is loopback")
    except NetworkBlockedError as exc:
        line(False, str(exc))
        raise typer.Exit(1) from exc
    from domain.kernel.errors import UntrustedServer
    from security import check_model_server

    try:
        owner = check_model_server(url, tuple(cfg.allowed_model_servers))
        line(owner is not None, f"port served by {owner}" if owner else "port owner unknown (lsof unavailable?)")
    except UntrustedServer as exc:
        line(False, str(exc))
        raise typer.Exit(1) from exc
    client = make_client(cfg.provider, cfg.base_url)
    try:
        models = client.list_models()
        version = getattr(client, "version", lambda: None)()
        line(True, f"{cfg.provider} reachable ({version or 'version unknown'}), {len(models)} model(s)")
        present = cfg.model in models or f"{cfg.model}:latest" in models
        line(present, f"model {cfg.model} " + ("installed" if present else f"missing (ollama pull {cfg.model})"))
        if present:
            remote = client.runs_remotely(cfg.model)
            line(not remote, f"model {cfg.model} runs on " + ("another server: refused" if remote else "this computer"))
        if present:
            evaluated, record = _eval_record(cfg, client)
            if hasattr(client, "build"):
                _print_build(client, cfg.model, evaluated=evaluated)
            line(evaluated, record)
    except ProviderError as exc:
        line(False, str(exc))
    host = os.environ.get("OLLAMA_HOST", "")
    if host:
        hostname = urlparse(host if "://" in host else f"http://{host}").hostname or ""
        safe = is_loopback_host(hostname)
        line(safe, f"OLLAMA_HOST={host}" + ("" if safe else " exposes Ollama to your network; use 127.0.0.1"))
    ok &= _recipes_ok(cfg)
    console.print("[dim]offline guard: non-loopback DNS and connections are blocked in this process[/]")
    raise typer.Exit(0 if ok else 1)


recipes_app = typer.Typer(no_args_is_help=True, help="Recipes: one tested converter per file format (TOML).")
app.add_typer(recipes_app, name="recipes")


def _recipe_store(config: Path | None) -> Any:
    from adapters.recipes import FsRecipeStore

    return FsRecipeStore(_config(config).recipes_dir.expanduser())


def _replay_all(store: Any, only: str | None = None) -> dict[str, list[str]]:
    from domain.statement.recipe import replay

    broken: dict[str, list[str]] = {}
    for recipe, sample, _ in store.list():
        if only and recipe.id != only:
            continue
        diffs = ["no regression sample"] if sample is None else replay(recipe, sample)
        if diffs:
            broken[recipe.id] = diffs
    return broken


@recipes_app.command(
    "list", help="Every recipe: built-in ones shipped with the package and the ones learned on this machine."
)
def recipes_list(config: ConfigOpt = None) -> None:
    table = RichTable("id", "origin", "bank", "kind", "columns", "sample rows", "location")
    for recipe, sample, where in _recipe_store(config).list():
        table.add_row(
            recipe.id,
            recipe.origin,
            recipe.bank or "-",
            recipe.fingerprint.kind,
            str(len(recipe.columns)),
            str(len(sample.rows)) if sample else "-",
            where,
        )
    console.print(table)


@recipes_app.command("show", help="Print a recipe as TOML.")
def recipes_show(
    recipe_id: Annotated[str, typer.Argument(help="Recipe id (see `recipes list`).")], config: ConfigOpt = None
) -> None:
    from adapters.recipes import dump_recipe

    found = _recipe_store(config).get(recipe_id)
    if found is None:
        console.print(f"[red]no recipe {recipe_id!r}[/]")
        raise typer.Exit(1)
    console.print(f"[dim]# {found[2]}[/]")
    console.print(dump_recipe(found[0]), markup=False, highlight=False)


@recipes_app.command(
    "test", help="Replay regression samples with no model: each recipe must reproduce its recorded rows exactly."
)
def recipes_test(
    recipe_id: Annotated[str | None, typer.Argument(help="One recipe; default all.")] = None, config: ConfigOpt = None
) -> None:
    store = _recipe_store(config)
    broken = _replay_all(store, recipe_id)
    total = sum(1 for r, _, _ in store.list() if not recipe_id or r.id == recipe_id)
    for rid, diffs in broken.items():
        console.print(f"[red]✗ {rid}[/]")
        for d in diffs[:10]:
            console.print(f"    {d}")
    console.print(f"{total - len(broken)}/{total} recipe(s) pass")
    raise typer.Exit(1 if broken or not total else 0)


def dash_context(config: Path | None) -> Any:
    from adapters.dashboard.context import DashboardContext

    file = config or (Path(named) if (named := os.environ.get("OCR_READER_CONFIG")) else None)
    cfg = _config(file)

    def check() -> tuple[bool, str]:
        from adapters.models.check import check_model

        return check_model(cfg)

    return DashboardContext(
        api_docs=f"http://127.0.0.1:{servers.SERVERS['api'].port}/docs",
        config=cfg,
        config_source=file.name if file else "the defaults, no config file",
        check_model=None if cfg.provider == "none" else check,
    )


def dash_sources(db: Path) -> tuple[dict[str, Any], Any]:
    from adapters.sidecar.wire import SOCKET_ENV

    socket = os.environ.get(SOCKET_ENV)
    if not socket:
        from adapters.telemetry.sqlite import SqliteRunStore

        return {}, SqliteRunStore(db)
    from adapters.sidecar_client import SidecarLink, SidecarServiceNotes, dashboard_store

    return dashboard_store(socket), SidecarServiceNotes(SidecarLink(socket))


@app.command(help="Local dashboard: KPIs, trend, runs, errors, per-run logs and metadata, read-only SQL.")
def dash(
    db: Annotated[Path, typer.Option(help="SQLite run store.")] = Path("out/ocr-reader.db"),
    port: Annotated[int, typer.Option(help="Port on 127.0.0.1.")] = servers.DASH_PORT,
    config: ConfigOpt = None,
) -> None:
    from adapters.dashboard import serve
    from adapters.telemetry.logs import EventLogHandler

    remote: dict[str, Any] = {}
    actions = logging.getLogger("ocr_reader.dashboard")
    actions.setLevel(logging.INFO)
    with contextlib.suppress(OSError, sqlite3.Error):
        remote, sink = dash_sources(db)
        actions.addHandler(EventLogHandler(sink))
    server = serve(db, port=port, context=dash_context(config), **remote)
    console.print(f"dashboard on http://127.0.0.1:{port}  (Ctrl+C or SIGTERM to stop)")
    signal.signal(signal.SIGTERM, _interrupt)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def _interrupt(signum: int, frame: object) -> None:
    raise KeyboardInterrupt


app.registered_commands += serve.cli.registered_commands + offline.cli.registered_commands
app.add_typer(servers.cli, name="servers")

COMMANDS = {
    "parse",
    "recipes",
    "doctor",
    "dash",
    "rebuild",
    "serve-api",
    "serve-mcp",
    "inspect",
    "validate",
    "servers",
}


def main() -> None:
    import sys

    args = sys.argv[1:]
    if args and args[0] not in COMMANDS and not args[0].startswith("-") and Path(args[0]).exists():
        sys.argv.insert(1, "parse")
    app()
