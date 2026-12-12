"""Recipes (engine, store, regression replay) and gates. No model server needed."""

from __future__ import annotations

import csv
import hashlib
import io
import os
import re
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from adapters.banks.toml_registry import TomlBankRegistry
from adapters.readers import FileReader
from adapters.recipes import FsRecipeStore, MemoryRecipeStore, builtin_folder, dump_recipe, load_recipe
from adapters.store.memory import MemoryArtifactStore
from application.pipeline import ParseStatementService
from application.ports import ParseOptions, ParseRequest
from application.settings import EngineSettings
from domain.document import SourceTable
from domain.gates import count_transaction_lines, evaluate, failures
from domain.mapping import norm_header
from domain.recipe import (
    Recipe,
    RecipeColumn,
    RecipeRun,
    RecipeSample,
    apply_recipe,
    fingerprint_for,
    make_sample,
    matches,
    replay,
    to_mapping,
)

from .corpus_files import corpus_file, truth
from .test_readers import TEXT_FILES
from .test_use_case import FakeLLM

HEADER = ["Datum", "Text", "Belopp", "Saldo"]
ROWS = [
    ["2026-10-01", "ICA NÄRA", "-123,50", "876,50"],
    ["2026-10-02", "LÖN", "1 000,00", "1 876,50"],
    ["2026-10-03", "SWISH", "-76,50", "1 800,00"],
]


def recipe(**kw) -> Recipe:
    base = {
        "id": "test-csv-abc",
        "fingerprint": fingerprint_for("csv", HEADER),
        "columns": [
            RecipeColumn(source="Datum", field="booking_date", date_format="%Y-%m-%d"),
            RecipeColumn(source="Text", field="description"),
            RecipeColumn(source="Belopp", field="amount"),
            RecipeColumn(source="Saldo", field="balance"),
        ],
        "decimal_mark": ",",
    }
    return Recipe(**(base | kw))


def table(header=HEADER, rows=ROWS, page=1) -> SourceTable:
    return SourceTable(page=page, index=1, header=list(header), rows=[list(r) for r in rows])


def _run(tables: list[SourceTable], rec: Recipe, **kw: Any) -> RecipeRun:
    run = apply_recipe(tables, rec, **kw)
    assert run is not None
    return run


def _got(store: FsRecipeStore | MemoryRecipeStore, recipe_id: str) -> tuple[Recipe, RecipeSample | None, str]:
    found = store.get(recipe_id)
    assert found is not None
    return found


# ------------------------------------------------------------------ the engine: fixed operations only


@pytest.mark.req("REQ-07")
def test_apply_recipe_maps_and_normalises():
    run = _run([table()], recipe())
    n = run.normalised
    assert [str(t.amount) for t in n.transactions] == ["-123.50", "1000.00", "-76.50"]
    assert n.balance_check.breaks == 0
    assert n.parse_errors == []
    assert run.tables_used == 1


@pytest.mark.req("REQ-07")
def test_recipe_header_match_tolerates_a_near_miss_but_not_a_different_table():
    mapping = to_mapping(recipe(), ["Datum", "Text", "Belop", "Saldo"])
    assert mapping is not None
    assert mapping.targets[2] == "amount"  # OCR typo
    assert apply_recipe([table(header=["Item", "2024", "2023"])], recipe()) is None


@pytest.mark.req("REQ-07")
def test_skip_patterns_drop_lines_and_are_counted():
    rows = [*ROWS, ["", "Summa transaktioner", "800,00", ""]]
    run = _run([table(rows=rows)], recipe(skip_patterns=[r"^\s*summa\b"]))
    assert len(run.normalised.transactions) == 3
    assert run.skipped_by_pattern == 1


@pytest.mark.req("REQ-07")
def test_wrapped_lines_join_only_when_the_recipe_says_so():
    rows = [ROWS[0], ["", "KORTKÖP 1234", "", ""], *ROWS[1:]]
    joined = _run([table(rows=rows)], recipe())
    assert "KORTKÖP 1234" in joined.normalised.transactions[0].description
    kept = _run([table(rows=rows)], recipe(join_wrapped_lines=False))
    assert "KORTKÖP" not in kept.normalised.transactions[0].description


@pytest.mark.req("REQ-07")
def test_tables_with_other_headers_are_reported_not_mixed_in():
    other = SourceTable(page=2, index=1, header=["Konto", "Ränta"], rows=[["1", "2"]])
    run = _run([table(), other], recipe())
    assert run.unmapped_tables == ["page 2 table 1"]
    assert len(run.normalised.transactions) == 3


@pytest.mark.req("REQ-07")
@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"columns": [RecipeColumn(source="Datum", field="booking_date")]}, "amount"),
        ({"sign": {"convention": "marker"}}, "direction"),
        ({"skip_patterns": ["x" * 200]}, "too long"),
        ({"skip_patterns": ["(unclosed"]}, ""),
        ({"id": "../../etc"}, ""),
        ({"default_currency": "kronor"}, ""),
    ],
)
def test_invalid_recipes_are_rejected(change, message):
    with pytest.raises((ValidationError, ValueError)) as err:
        recipe(**change)
    assert message in str(err.value)


@pytest.mark.req("REQ-07")
def test_recipe_columns_reject_unknown_fields_and_non_strptime_formats():
    with pytest.raises(ValidationError):
        RecipeColumn(source="X", field="total_wealth")
    with pytest.raises(ValidationError):
        RecipeColumn(source="X", field="booking_date", date_format="YYYY-MM-DD")


@pytest.mark.req("REQ-07")
def test_fingerprint_needs_kind_header_and_required_phrases():
    r = recipe(fingerprint=fingerprint_for("csv", HEADER).model_copy(update={"required_phrases": ["Nordbank"]}))
    assert matches(r, "csv", [" datum ", "TEXT", "Belopp", "Saldo"], "Nordbank AB kontoutdrag")
    assert not matches(r, "csv", HEADER, "Other bank")
    assert not matches(r, "xlsx", HEADER, "Nordbank")


@pytest.mark.req("REQ-07")
def test_replay_accepts_a_currency_found_where_the_sample_had_none():
    sample = make_sample(table(), recipe())
    assert sample is not None
    assert {e["currency"] for e in sample.expected} == {""}
    assert replay(recipe(default_currency="SEK"), sample) == []
    eur = sample.model_copy(update={"expected": [{**e, "currency": "EUR"} for e in sample.expected]})
    assert "row 1 currency: expected 'EUR', got 'SEK'" in replay(recipe(default_currency="SEK"), eur)


@pytest.mark.req("REQ-07")
def test_toml_round_trip_is_exact():
    r = recipe(skip_patterns=[r"^summa"], bank="Nordbank", default_currency="SEK")
    assert load_recipe(dump_recipe(r)) == r


@pytest.mark.req("REQ-07")
def test_replay_reproduces_sample_and_catches_drift():
    r = recipe()
    sample = make_sample(table(), r)
    assert sample is not None
    assert replay(r, sample) == []
    drifted = r.model_copy(
        update={
            "columns": [
                *r.columns[:2],
                RecipeColumn(source="Belopp", field="extra"),
                RecipeColumn(source="Saldo", field="amount"),
            ]
        }
    )
    assert replay(drifted, sample)
    truncated = sample.model_copy(update={"rows": sample.rows[:1]})
    assert replay(r, truncated) == ["1 rows instead of 3"]


# ------------------------------------------------------------------ gates


@pytest.mark.req("REQ-07")
def test_row_counter_reads_transaction_lines_only():
    text = (
        "Kontoutdrag 2026-10-01 – 2026-10-31\nDatum Text Belopp\n2026-10-01 ICA -123,50 876,50\n"
        "2026-10-02 LÖN 1 000,00\nSida 1 av 2\n01.10.2026 KORT 12.00\n"
    )
    assert count_transaction_lines(text) == 3


@pytest.mark.req("REQ-07")
def test_row_counter_reads_a_reference_before_the_date():
    text = (
        "Trans referens Bokf dag Trans dag Text Belopp Saldo\n"
        "2021-123456 2021-10-18 2021-10-18 ICA - 123,50 10 876,50 2021-10-18 2021-10-18\n"
        "2021-AB 2021-10-19 2021-10-19 1 000,00 11 876,50 2021-10-19 2021-10-19\n"
        "Period: 2021-10-01 - 2021-12-31\nUtgående saldo 2021-12-31 11 876,50\n"
    )
    assert count_transaction_lines(text) == 2


@pytest.mark.req("REQ-07")
def test_gates_pass_on_clean_data_and_name_every_failure():
    good = _run([table()], recipe()).normalised
    assert failures(evaluate(good, source_lines=3)) == []
    gates = {g.name: g for g in evaluate(good, source_lines=4, failed_pages=1, page_warnings=["page 2: ragged"])}
    assert not gates["row_count"].passed
    assert "4 transaction line(s)" in gates["row_count"].detail
    assert not gates["all_pages_read"].passed
    assert not gates["page_checks"].passed
    bad = _run([table(rows=[*ROWS[:2], ["2026-10-03", "SWISH", "-67,50", "1 800,00"]])], recipe()).normalised
    assert [f.split(":")[0] for f in failures(evaluate(bad))] == ["balance_chain"]


@pytest.mark.req("REQ-07")
def test_opening_plus_sum_must_equal_printed_closing():
    rows = [["", "Ingående saldo", "", "1 000,00"], *ROWS, ["", "Utgående saldo", "", "1 800,00"]]
    ok = _run([table(rows=rows)], recipe()).normalised
    gate = next(g for g in evaluate(ok) if g.name == "opening_plus_sum_is_closing")
    assert gate.applicable
    assert gate.passed
    rows[-1] = ["", "Utgående saldo", "", "1 900,00"]
    bad = _run([table(rows=rows)], recipe()).normalised
    gate = next(g for g in evaluate(bad) if g.name == "opening_plus_sum_is_closing")
    assert not gate.passed
    assert "printed closing 1900" in gate.detail


@pytest.mark.req("REQ-07")
def test_wrong_date_fails_the_dates_gate():
    rows = [ROWS[0], ["2026-01-02", "LÖN", "1 000,00", "1 876,50"], ROWS[2]]
    n = _run([table(rows=rows)], recipe()).normalised
    assert [f.split(":")[0] for f in failures(evaluate(n))] == ["dates"]


# ------------------------------------------------------------------ store


@pytest.mark.req("REQ-07")
def test_fs_store_is_private_and_learned_recipe_overrides_builtin(tmp_path):
    builtin_id, builtin_sample = next((r.id, s) for r, s in builtin_folder().items())
    store = FsRecipeStore(tmp_path / "recipes")
    assert _got(store, builtin_id)[2] == "builtin"
    mine = recipe(id=builtin_id, description="mine")
    where = store.save(mine, builtin_sample)
    assert _got(store, builtin_id)[0].description == "mine"
    assert where.endswith(builtin_id)
    assert oct(Path(where).stat().st_mode)[-3:] == "700"
    assert oct((Path(where) / "recipe.toml").stat().st_mode)[-3:] == "600"
    (Path(where) / "recipe.toml").write_text("id = 'broken'")  # a broken file is skipped, never half-applied
    assert _got(store, builtin_id)[2] == "builtin"


@pytest.mark.req("REQ-07")
def test_header_signature_is_sha256_16_and_builtin_ids_embed_it():
    from domain.mapping import header_signature

    sig = header_signature(HEADER)
    assert len(sig) == 16
    assert sig == hashlib.sha256("|".join(norm_header(h) for h in HEADER).encode()).hexdigest()[:16]
    assert fingerprint_for("csv", HEADER).signature == sig
    assert all(re.search(r"-[0-9a-f]{16}$", r.id) for r, _ in builtin_folder().items())


@pytest.mark.req("REQ-07")
def test_recipe_stored_under_an_old_sha1_id_is_still_found(tmp_path):
    old_sig = hashlib.sha1("|".join(norm_header(h) for h in HEADER).encode(), usedforsecurity=False).hexdigest()[:12]
    old = recipe(id=f"any-csv-{old_sig}")
    store = FsRecipeStore(tmp_path / "recipes", include_builtin=False)
    store.save(old, None)
    found = store.find("csv", HEADER, "")
    assert found is not None
    assert found.id == old.id
    assert store.get(old.id) is not None


@pytest.mark.req("REQ-07")
def test_memory_store_learned_recipe_wins():
    builtin_id = next(r.id for r, _ in builtin_folder().items())
    store = MemoryRecipeStore(include_builtin=True)
    store.save(recipe(id=builtin_id, description="mine"), None)
    assert _got(store, builtin_id)[0].description == "mine"
    assert sum(1 for r, _, _ in store.list() if r.id == builtin_id) == 1


# ------------------------------------------------------------------ regression replay: every shipped and saved recipe


def _all_recipes() -> list[tuple[str, Recipe, RecipeSample | None]]:
    out = [("builtin", r, s) for r, s in builtin_folder().items()]
    saved = Path(os.environ.get("OCR_READER_RECIPES", "~/.ocr-reader/recipes")).expanduser()
    out += [(str(saved), r, s) for r, s, where in FsRecipeStore(saved, include_builtin=False).list()]
    return out


@pytest.mark.req("REQ-07")
def test_builtin_recipes_exist():
    assert len(list(builtin_folder().items())) >= 15


@pytest.mark.req("REQ-07")
@pytest.mark.parametrize(("where", "r", "sample"), _all_recipes(), ids=lambda x: getattr(x, "id", None))
def test_every_recipe_replays_its_regression_sample(where, r, sample):
    assert sample is not None, f"{r.id} ({where}) has no regression sample"
    assert replay(r, sample) == [], f"{r.id} ({where}) no longer reproduces its sample"


def _builtin_service(llm=None) -> ParseStatementService:
    return ParseStatementService(
        reader=FileReader(dpi=72),
        store=MemoryArtifactStore(),
        banks=TomlBankRegistry(),
        recipes=MemoryRecipeStore(include_builtin=True),
        llm=llm,
        settings=EngineSettings(model="m"),
    )


@pytest.mark.req("REQ-07")
@pytest.mark.parametrize("name", [*TEXT_FILES, "digital.pdf"])
def test_every_fixture_format_runs_from_a_builtin_recipe_without_a_model(name):
    llm = FakeLLM([AssertionError("no model call expected")])
    r = _builtin_service(llm).parse(ParseRequest(data=corpus_file(name)[1], filename=name))
    m = r.metadata
    assert m.status == "ok", m.quality.review_reasons
    assert m.recipe.method == "recipe"
    assert m.recipe.origin == "builtin"
    assert m.models.calls == 0
    assert not llm.calls
    assert len(r.report.transactions) == len(truth(name))


# ------------------------------------------------------------------ held-out format: unknown headers + preamble

GERMAN_HEADER = ["Buchungstag", "Wertstellung", "Verwendungszweck", "Umsatz in EUR", "Kontostand"]
GERMAN_RECIPE = {
    "targets": ["booking_date", "value_date", "description", "amount", "balance"],
    "decimal_mark": ",",
    "sign_convention": "signed",
    "date_formats": {"booking_date": "%d.%m.%Y", "value_date": "%d.%m.%Y"},
    "skip_patterns": [],
}


def _de_date(iso: str) -> str:
    y, m, d = iso.split("-")
    return f"{d}.{m}.{y}"


def _de_amount(value: str) -> str:
    return f"{Decimal(value):,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".")


def german_csv() -> bytes:
    """The corpus Handelsbanken rows as a German bank export: preamble, dd.mm.yyyy, 1.234,56."""
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\n")
    w.writerows(
        [
            ["Revolut Bank UAB"],
            ["BIC REVOLT21"],
            ["Kontoauszug"],
            ["Kunde: Erika Muster"],
            ["Zeitraum: 01.03.2026 - 30.04.2026"],
            [],
            GERMAN_HEADER,
        ]
    )
    for r in truth("hb_export.csv"):
        w.writerow(
            [
                _de_date(r["booking_date"]),
                _de_date(r["value_date"]),
                r["description"],
                _de_amount(r["amount"]),
                _de_amount(r["balance"]),
            ]
        )
    return buf.getvalue().encode("utf-8")


@pytest.mark.req("REQ-07")
def test_held_out_format_drafts_once_then_runs_without_a_model():
    llm = FakeLLM([GERMAN_RECIPE])  # first sight of the format: the bank is found by rule, one recipe draft
    svc = _builtin_service(llm)
    first = svc.parse(ParseRequest(data=german_csv(), filename="umsaetze.csv"))
    assert first.metadata.status == "ok", first.metadata.quality.review_reasons
    assert first.metadata.recipe.method == "model"
    assert first.metadata.recipe.saved
    assert len(llm.calls) == 1
    assert first.metadata.bank.name == "Revolut"
    assert "Kontoauszug" in llm.calls[0]["prompt"]  # the preamble is context for the draft
    second = svc.parse(ParseRequest(data=german_csv(), filename="umsaetze-2.csv"))
    assert second.metadata.recipe.method == "recipe"
    assert second.metadata.models.calls == 0
    assert len(llm.calls) == 1
    assert second.report.transactions == first.report.transactions


@pytest.mark.req("REQ-07")
def test_cli_recipes_test_and_list_pass_on_builtins(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from adapters.cli import app

    cfg = tmp_path / "c.toml"
    cfg.write_text(f'recipes_dir = "{tmp_path / "recipes"}"\n')
    runner = CliRunner()
    result = runner.invoke(app, ["recipes", "test", "-c", str(cfg)])
    assert result.exit_code == 0, result.output
    assert "recipe(s) pass" in result.output
    assert runner.invoke(app, ["recipes", "list", "-c", str(cfg)]).exit_code == 0
    rid = next(r.id for r, _ in builtin_folder().items())
    assert "[fingerprint]" in runner.invoke(app, ["recipes", "show", rid, "-c", str(cfg)]).output


@pytest.mark.req("REQ-07")
def test_parse_options_carry_learn_flag():
    assert ParseOptions(learn_recipes=False).learn_recipes is False


@pytest.mark.req("REQ-07")
def test_draft_guards_reject_empty_booking_date_and_ignore_constant_ui_label():
    header = [*GERMAN_HEADER, "Leer", "Aktion"]
    rows = list(csv.reader(io.StringIO(german_csv().decode()), delimiter=";"))
    at = rows.index(GERMAN_HEADER)
    buf = io.StringIO()
    csv.writer(buf, delimiter=";", lineterminator="\n").writerows(
        r if i < at else [*r, "", "Details"] if i > at else header for i, r in enumerate(rows)
    )
    data = buf.getvalue().encode()
    bad = {
        **GERMAN_RECIPE,
        "targets": ["ignore", "value_date", "description", "amount", "balance", "booking_date", "extra"],
    }
    good = {**GERMAN_RECIPE, "targets": [*GERMAN_RECIPE["targets"], "ignore", "extra"]}
    llm = FakeLLM([bad, good])
    r = _builtin_service(llm).parse(ParseRequest(data=data, filename="umsaetze.csv"))
    assert len(llm.calls) == 2
    assert "empty column" in llm.calls[1]["prompt"]
    assert r.metadata.recipe.revisions == 1
    assert r.metadata.recipe.method == "model"
    assert r.metadata.recipe.columns["Buchungstag"] == "booking_date"
    assert r.metadata.recipe.columns["Aktion"] == "ignore"


@pytest.mark.req("REQ-07")
@pytest.mark.parametrize("broken", [b"{not json", b"{}", b"\xff\xfe"])
def test_corrupt_sample_counts_as_missing_and_the_recipe_still_loads(tmp_path: Path, broken: bytes):
    store = FsRecipeStore(tmp_path, include_builtin=False)
    recipe = next(r for r, _ in builtin_folder().items())
    store.save(recipe, None)
    (tmp_path / recipe.id / "sample.json").write_bytes(broken)
    assert [(r.id, sample) for r, sample, _ in store.list()] == [(recipe.id, None)]
