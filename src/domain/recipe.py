"""Recipes: one tested converter per source format, as data. A fixed engine runs them; nothing is ever executed.

A recipe says how one format becomes the common schema: which header identifies it (fingerprint), which source
column is which standard field, date formats, decimal mark, sign convention, which lines to skip, and whether
wrapped text lines join the row above. It is TOML on disk, reviewable by a person, and carries a regression sample.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Literal, cast

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, field_validator, model_validator

from domain.document import SourceTable
from domain.left_out import unmapped_table
from domain.mapping import (
    DEBIT_MARKERS,
    FIELDS,
    Applied,
    ColumnMapping,
    apply_mapping,
    edit_distance,
    header_signature,
    norm_header,
)
from domain.normalise import AccountId, Normalised, normalise
from domain.report import Transaction
from domain.safe_pattern import MAX_MATCH_CHARS
from domain.skip_patterns import pattern_problem
from domain.values import money

FileKind = Literal["csv", "txt", "xlsx", "xls", "ods", "html", "pdf", "image", "camt053", "ofx", "mt940"]
BANK_FILE_KINDS = frozenset({"camt053", "ofx", "mt940"})  # their readers give a dot decimal mark
Origin = Literal["builtin", "alias", "model", "manual"]
MAX_SKIP_PATTERNS = 12
MAX_SAMPLE_ROWS = 40


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Fingerprint(_Model):
    """What identifies the format: file kind + normalised header + optional phrases that must appear."""

    kind: FileKind
    header: list[str] = Field(description="Normalised header labels, in order.")
    required_phrases: list[str] = Field(default_factory=list)

    @property
    def signature(self) -> str:
        return header_signature(self.header)


class ReaderSpec(_Model):
    """How the reader found the table (recorded; checked on later files of the same format)."""

    encoding: str | None = None
    delimiter: str | None = None


class RecipeColumn(_Model):
    source: str = Field(description="Header label as printed.")
    field: str = Field(description="Standard field, 'extra' (kept in extra) or 'ignore'.")
    date_format: str | None = Field(default=None, description="strptime pattern for date fields.")

    @field_validator("field")
    @classmethod
    def _known_field(cls, v: str) -> str:
        if v not in FIELDS and v not in ("extra", "ignore"):
            raise ValueError(f"unknown field {v!r}")
        return v

    @field_validator("date_format")
    @classmethod
    def _strptime(cls, v: str | None) -> str | None:
        if v is not None and ("%" not in v or len(v) > 40):
            raise ValueError(f"not a strptime pattern: {v!r}")
        return v


class SignSpec(_Model):
    convention: Literal["signed", "debit_credit", "marker", "unsigned"] = "signed"
    debit_markers: list[str] = Field(default_factory=lambda: list(DEBIT_MARKERS))


class Recipe(_Model):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9._-]{2,80}$")
    version: int = Field(default=1, ge=1)
    origin: Origin = "manual"
    bank: str | None = None
    description: str = ""
    fingerprint: Fingerprint
    reader: ReaderSpec = Field(default_factory=ReaderSpec)
    columns: list[RecipeColumn]
    decimal_mark: Literal[",", "."] | None = None
    thousands: str | None = Field(default=None, max_length=1)
    sign: SignSpec = Field(default_factory=SignSpec)
    skip_patterns: list[str] = Field(default_factory=list, max_length=MAX_SKIP_PATTERNS)
    join_wrapped_lines: bool = True
    default_currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    _refused: tuple[str, ...] = PrivateAttr(default=())  # never stored, kept by model_copy

    @field_validator("skip_patterns")
    @classmethod
    def _patterns(cls, v: list[str]) -> list[str]:
        for p in v:
            if problem := pattern_problem(p):
                raise ValueError(problem)
        return v

    @property
    def refused_patterns(self) -> tuple[str, ...]:
        return self._refused

    def without_patterns(self, refused: tuple[str, ...]) -> Recipe:
        """A copy that knows its draft lost skip patterns (why, one entry each): its result always needs review."""
        copy = self.model_copy()
        copy._refused = refused
        return copy

    @model_validator(mode="after")
    def _consistent(self) -> Recipe:
        targets = [c.field for c in self.columns]
        problems = ColumnMapping(header=[c.source for c in self.columns], targets=targets).problems()
        if problems:
            raise ValueError("; ".join(problems))
        if self.sign.convention == "marker" and "direction" not in targets:
            raise ValueError("sign convention 'marker' needs a direction column")
        if self.sign.convention == "debit_credit" and not {"debit", "credit"} & set(targets):
            raise ValueError("sign convention 'debit_credit' needs debit/credit columns")
        return self


# --------------------------------------------------------------------------- matching


def fingerprint_for(kind: FileKind, header: list[str]) -> Fingerprint:
    return Fingerprint(kind=kind, header=[norm_header(h) for h in header if h.strip()])


def matches(recipe: Recipe, kind: str, header: list[str], text: str) -> bool:
    fp = recipe.fingerprint
    if fp.kind != kind or [norm_header(h) for h in header if h.strip()] != fp.header:
        return False
    low = text.lower()
    return all(p.lower() in low for p in fp.required_phrases)


def to_mapping(recipe: Recipe, header: list[str]) -> ColumnMapping | None:
    """Position-based mapping of a table header through the recipe (exact label, then a near-miss)."""
    wanted = {norm_header(c.source): c for c in recipe.columns}
    targets: list[str] = []
    used: set[str] = set()
    for label in header:
        n = norm_header(label)
        col = wanted.get(n)
        if col is None and len(n) >= 5:
            near = [(edit_distance(n, k), k) for k in wanted if k not in used and abs(len(k) - len(n)) <= 2]
            near = [(d, k) for d, k in near if d <= (1 if len(k) < 9 else 2)]
            col = wanted[min(near)[1]] if near else None
        if col is None:
            targets.append("extra" if label.strip() else "ignore")
            continue
        used.add(norm_header(col.source))
        targets.append(col.field)
    mapping = ColumnMapping(
        header=list(header),
        targets=targets,
        date_formats={c.field: c.date_format for c in recipe.columns if c.date_format},
        decimal_mark="." if recipe.fingerprint.kind in BANK_FILE_KINDS else recipe.decimal_mark,
        debit_markers=recipe.sign.debit_markers,
        method="profile",
    )
    return None if mapping.problems() else mapping


# --------------------------------------------------------------------------- engine


@dataclass
class RecipeRun:
    normalised: Normalised
    applied: Applied
    mapping: ColumnMapping
    tables_used: int
    skipped_by_pattern: int = 0
    unmapped_tables: list[str] = field(default_factory=list)
    refused_patterns: tuple[str, ...] = ()


def apply_recipe(
    tables: list[SourceTable],
    recipe: Recipe,
    *,
    account: AccountId = None,
    default_currency: str | None = None,
    period: tuple[date, date] | None = None,
    day_first: bool = True,
    check: Callable[[], None] = lambda: None,
) -> RecipeRun | None:
    """Run a recipe over the tables it applies to (in page order). Fixed operations only:
    map columns → join wrapped lines → drop lines matching skip patterns → normalise (dates, amounts, signs,
    currency, order). None when no table matches the recipe. ``check`` runs before each row is matched against the
    skip patterns and may raise: one row is bounded (``safe_pattern``), the number of rows is not."""
    applied = Applied()
    primary: ColumnMapping | None = None
    used = 0
    unmapped: list[SourceTable] = []
    for t in tables:
        m = to_mapping(recipe, t.header)
        if m is None:
            unmapped.append(t)
            continue
        primary = primary or m
        first = len(applied.rows)
        apply_mapping([t], m, applied, join_wrapped=recipe.join_wrapped_lines)
        if m.targets != primary.targets:  # its columns stand in another order than ``primary.header`` says
            for r in applied.rows[first:]:
                r.cells = ()
        used += 1
    if primary is None:
        return None
    before = len(applied.rows)
    if recipe.skip_patterns:
        patterns = [re.compile(p, re.I) for p in recipe.skip_patterns]
        kept = []
        for r in applied.rows:
            check()
            if not any(p.search(r.text[:MAX_MATCH_CHARS]) for p in patterns):
                kept.append(r)
        applied.rows = kept
    n = normalise(
        applied.rows,
        primary,
        account=account,
        default_currency=recipe.default_currency or default_currency,
        day_first=day_first,
        period=period,
    )
    columns = len(primary.header)
    n.unmapped = [u for t in unmapped if (u := unmapped_table(t, columns))]
    left = [f"page {t.page} table {t.index}" for t in unmapped]
    return RecipeRun(n, applied, primary, used, before - len(applied.rows), left, recipe.refused_patterns)


def recipe_from_mapping(
    mapping: ColumnMapping,
    kind: FileKind,
    *,
    origin: Origin,
    bank: str | None = None,
    normalised: Normalised | None = None,
    reader: ReaderSpec | None = None,
    currency: str | None = None,
) -> Recipe:
    """Freeze a mapping that worked (aliases or a model draft) as a recipe, with the formats the run decided."""
    formats = normalised.info.date_formats if normalised else {}
    columns = [
        RecipeColumn(source=h, field=t, date_format=formats.get(t) if t in ("booking_date", "value_date") else None)
        for h, t in zip(mapping.header, mapping.targets, strict=True)
        if h.strip() or t != "ignore"
    ]
    convention = "signed"
    if "direction" in mapping.targets:
        convention = "marker"
    elif {"debit", "credit"} & set(mapping.targets) and "amount" not in mapping.targets:
        convention = "debit_credit"
    elif normalised and normalised.info.sign_convention and normalised.info.sign_convention.startswith("unsigned"):
        convention = "unsigned"
    fp = fingerprint_for(kind, mapping.header)
    slug = re.sub(r"[^a-z0-9]+", "-", (bank or "any").lower()).strip("-") or "any"
    return Recipe(
        id=f"{slug}-{kind}-{fp.signature}",
        origin=origin,
        bank=bank,
        description=f"{kind} with columns: {', '.join(h for h in mapping.header if h.strip())}",
        fingerprint=fp,
        reader=reader or ReaderSpec(),
        columns=columns,
        decimal_mark=cast(Literal[",", "."] | None, (normalised.info.decimal_mark if normalised else None))
        or mapping.decimal_mark,
        sign=SignSpec(convention=convention, debit_markers=mapping.debit_markers),
        default_currency=currency,
    )


# --------------------------------------------------------------------------- regression samples


class RecipeSample(_Model):
    """A slice of the source table (as the reader produced it) and the common-schema rows it must give."""

    header: list[str]
    rows: list[list[str]]
    expected: list[dict[str, str]]


SAMPLE_FIELDS = ("booking_date", "value_date", "description", "amount", "currency", "balance", "counterparty",
                 "reference", "bank_reference")  # fmt: skip


def sample_rows(transactions: list[Transaction]) -> list[dict[str, str]]:
    out = []
    for t in transactions:
        out.append(
            {
                "booking_date": t.booking_date.isoformat(),
                "value_date": t.value_date.isoformat() if t.value_date else "",
                "description": t.description,
                "amount": f"{money(t.amount):f}",
                "currency": t.currency or "",
                "balance": f"{money(t.balance):f}" if t.balance is not None else "",
                "counterparty": t.counterparty or "",
                "reference": t.reference or "",
                "bank_reference": t.bank_reference or "",
            }
        )
    return out


def make_sample(table: SourceTable, recipe: Recipe, *, max_rows: int = MAX_SAMPLE_ROWS) -> RecipeSample | None:
    """First rows of a table + what the recipe makes of them, now. Replaying must reproduce it exactly."""
    head = SourceTable(page=1, index=1, header=table.header, rows=table.rows[:max_rows])
    run = apply_recipe([head], recipe)
    if run is None or not run.normalised.transactions:
        return None
    return RecipeSample(header=head.header, rows=head.rows, expected=sample_rows(run.normalised.transactions))


def replay(recipe: Recipe, sample: RecipeSample) -> list[str]:
    """Differences between what the recipe produces from its sample now and what was recorded (empty = pass). A
    currency found where the sample recorded none is no difference: samples saved before it was read stay valid."""
    run = apply_recipe([SourceTable(page=1, index=1, header=sample.header, rows=sample.rows)], recipe)
    got = sample_rows(run.normalised.transactions) if run else []
    if len(got) != len(sample.expected):
        return [f"{len(got)} rows instead of {len(sample.expected)}"]
    diffs = []
    for i, (g, e) in enumerate(zip(got, sample.expected, strict=True), start=1):
        for k in SAMPLE_FIELDS:
            if g.get(k, "") != e.get(k, "") and (k != "currency" or e.get(k)):
                diffs.append(f"row {i} {k}: expected {e.get(k, '')!r}, got {g.get(k, '')!r}")
    return diffs
