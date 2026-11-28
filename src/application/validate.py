"""``ValidateStatement``: deterministic checks over CSV text, no model calls.

Accepts the standard schema (``booking_date,amount,...``) or a bank export header with known column names, runs the
fixed normalisation (dates, amounts, signs, order) and the gates (rows, parse errors, balance chain, dates). Rows of
several accounts are checked per account.
"""

from __future__ import annotations

from application.account_quality import merge_quality
from application.inspect import main_layout
from application.ports import DocumentReader
from application.validate_accounts import account_tables
from domain.compare import compare_text
from domain.errors import EmptyFile, MappingFailed, NoTableFound
from domain.gates import evaluate, failures
from domain.mapping import alias_mapping
from domain.recipe import RecipeRun, apply_recipe, recipe_from_mapping
from domain.report import Gate, Quality


def apply_quality(q: Quality, run: RecipeRun, gates: list[Gate]) -> Quality:
    """Fill ``q`` from a recipe run and its gates (shared by ``parse`` and ``validate_csv``)."""
    n = run.normalised
    q.rows = len(n.transactions)
    q.parse_errors = len(n.parse_errors)
    q.error_rate = round(q.parse_errors / (q.rows + q.parse_errors), 4) if q.rows + q.parse_errors else 0.0
    q.skipped_lines = len(n.skipped) + run.skipped_by_pattern
    q.balance_check = n.balance_check
    q.date_check = n.date_check
    q.gates = gates
    q.warnings.extend(f"parse error: {e}" for e in n.parse_errors[:20])
    if run.applied.merged_lines:
        q.warnings.append(f"{run.applied.merged_lines} wrapped line(s) merged into the row above")
    verified = n.balance_check.pass_rate
    q.estimated_quality = round((verified if verified is not None else 0.9) * (1 - q.error_rate), 4)
    failed = failures(gates)
    q.data_verified = not failed
    q.review_reasons = failed
    return q


def accuracy_into(q: Quality, csv_text: str, expected_csv_text: str) -> None:
    """Cell accuracy of ``csv_text`` against a ground-truth CSV (benchmarks, ``expected_csv_text`` option)."""
    result = compare_text(csv_text, expected_csv_text)
    q.accuracy = round(result.cell_accuracy, 6)
    q.accuracy_details = {
        "expected_rows": result.expected_rows,
        "actual_rows": result.actual_rows,
        "exact_rows": result.exact_rows,
        "missing_rows": len(result.missing_rows),
        "extra_rows": len(result.extra_rows),
        "per_column": {
            c: k / result.expected_rows if result.expected_rows else 1.0 for c, k in result.correct_cells.items()
        },
        "mismatches": result.mismatches[:20],
    }


def validate_csv_text(
    reader: DocumentReader, csv_text: str, *, default_currency: str | None = None, day_first: bool = True
) -> Quality:
    if not csv_text.strip():
        raise EmptyFile("CSV text is empty")
    read = reader.read(csv_text.encode("utf-8"), "validate.csv")
    tables = [t for p in read.document.pages for t in p.tables]
    main = main_layout(tables)
    if not main:
        raise NoTableFound("no transaction rows in the CSV text")
    mapping = alias_mapping(main[0].header)
    if mapping is None:
        raise MappingFailed("CSV columns are neither the standard schema nor known bank column names")
    recipe, parts = recipe_from_mapping(mapping, "csv", origin="alias"), account_tables(tables)
    runs = [apply_recipe(t, recipe, default_currency=default_currency, day_first=day_first) for t in parts]
    known = [run for run in runs if run is not None]
    if len(known) != len(runs):  # pragma: no cover - the mapping came from this header
        raise MappingFailed("CSV columns could not be applied")
    q = Quality(warnings=list(read.warnings))
    if len(known) == 1:
        return apply_quality(q, known[0], evaluate(known[0].normalised))
    return merge_quality(q, [apply_quality(Quality(), run, evaluate(run.normalised)) for run in known])
