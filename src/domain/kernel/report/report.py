from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import ConfigDict, Field

from domain.kernel.report.run_info import VLM_METHODS as VLM_METHODS
from domain.kernel.report.run_info import EnvironmentInfo as EnvironmentInfo
from domain.kernel.report.run_info import ExecutionPath as ExecutionPath
from domain.kernel.report.run_info import InputInfo as InputInfo
from domain.kernel.report.run_info import ModelsInfo as ModelsInfo
from domain.kernel.report.run_info import PageExtraction as PageExtraction
from domain.kernel.report.run_info import ReportModel as _Model
from domain.kernel.report.run_info import Timings as Timings
from domain.kernel.report.run_info import execution_summary as execution_summary

SCHEMA_VERSION = "3.1"

CSV_COLUMNS = (
    "transaction_id",
    "booking_date",
    "value_date",
    "description",
    "amount",
    "currency",
    "balance",
    "counterparty",
    "reference",
    "bank",
    "account",
    "source_file",
    "source_page",
    "source_row",
    "extra",
    "bank_reference",
)

CURRENCY_PATTERN = r"^[A-Z]{3}$"


class Transaction(_Model):
    transaction_id: str = Field(description="Stable id: hash of account, date, amount, description, occurrence.")
    account_index: int = Field(default=0, ge=0, description="Index into the report's ``accounts``.")
    booking_date: date = Field(description="Date the bank booked the transaction (Reskontradatum, Bokföringsdag).")
    value_date: date | None = Field(default=None, description="Transaction / value date when the source has one.")
    description: str = Field(description="Original description text, whitespace-normalised.")
    description_raw: str = Field(default="", description="Description as read: inner whitespace is kept.")
    amount: Decimal = Field(
        description="Signed amount: negative = money out. Exact, never rounded, at least two decimals."
    )
    currency: str | None = Field(default=None, pattern=CURRENCY_PATTERN, description="ISO 4217 code.")
    balance: Decimal | None = Field(
        default=None, description="Running balance after this transaction, if the source has it."
    )
    counterparty: str | None = None
    reference: str | None = Field(default=None, description="Message / reference / OCR number from a mapped column.")
    bank_reference: str | None = Field(
        default=None, description="The bank's own id of the entry: voucher number, FITID, AcctSvcrRef."
    )
    source_page: int | None = Field(default=None, description="1-based page (PDF/image) or sheet number.")
    source_row: int | None = Field(default=None, description="1-based row within the source table.")
    extraction_method: Literal["text", "ocr", "ocr+text_layer", "sheet"] | None = Field(
        default=None, description="How the source page was read; None in reports written before this field existed."
    )
    source: Literal["ai", "code"] | None = Field(
        default=None,
        description='Who read the row: "ai" = the vision model, "code" = a parser. None in reports before 3.1.',
    )
    balance_verified: bool | None = Field(
        default=None,
        description="True when previous balance + amount = this balance; False when not; None if not checkable.",
    )
    extra: dict[str, str] = Field(default_factory=dict, description="Source columns with no standard field.")
    raw: list[str] = Field(
        default_factory=list,
        description="The source cells, one per ``source_columns`` entry. A line wrapped under the row is only in "
        "``description_raw``. Empty when the row's table differs from those columns.",
    )


class BankInfo(_Model):
    name: str | None = None
    key: str | None = Field(default=None, description="Stable id of a registered bank; never renamed.")
    bic: str | None = None
    country: str | None = Field(default=None, description="ISO 3166-1 alpha-2.")
    confidence: float = Field(default=0.0, ge=0, le=1)
    method: Literal["rule", "model", "recipe", "none"] = Field(
        default="none",
        description="rule = registry evidence; model = named by the model; recipe = the format's recipe.",
    )
    evidence: list[str] = Field(default_factory=list)


class AccountInfo(_Model):
    number: str | None = None
    iban: str | None = None
    holder: str | None = None
    currency: str | None = Field(default=None, pattern=CURRENCY_PATTERN)


class AccountStatement(_Model):
    model_config = ConfigDict(
        json_schema_extra={"description": "One account in one currency: what the report says of its rows."}
    )
    account: AccountInfo = Field(default_factory=AccountInfo)
    currency: str | None = Field(default=None, pattern=CURRENCY_PATTERN)
    period_start: date | None = None
    period_end: date | None = None
    opening_balance: Decimal | None = None
    closing_balance: Decimal | None = None
    pending_rows: int = Field(default=0, description="Rows not booked yet. They are in no total and no transaction.")
    rows: int = Field(default=0, description="Transactions with this entry's ``account_index``.")


class StatementReport(_Model):
    model_config = ConfigDict(
        json_schema_extra={
            "description": (
                "With several ``accounts``, ``account`` is empty, the balances are null and ``currency`` is "
                "the common one."
            )
        }
    )
    schema_version: str = SCHEMA_VERSION
    bank: BankInfo = Field(default_factory=BankInfo)
    account: AccountInfo = Field(default_factory=AccountInfo)
    accounts: list[AccountStatement] = Field(
        default_factory=list,
        description="One per account and currency, in file order; one for an ordinary file. Empty when the run failed.",
    )
    currency: str | None = Field(default=None, pattern=CURRENCY_PATTERN)
    period_start: date | None = None
    period_end: date | None = None
    opening_balance: Decimal | None = None
    closing_balance: Decimal | None = None
    file_type: str | None = Field(default=None, description="Format by content; the values of ``InputInfo.file_type``.")
    layout_id: str | None = Field(default=None, description="Recipe that read the file; the same for one format.")
    source_columns: list[str] = Field(default_factory=list, description="Header cells as the source spells them.")
    pending_rows: int = Field(default=0, description="Rows not booked yet. They are in no total and no transaction.")
    transactions: list[Transaction] = Field(
        default_factory=list, description="Accounts in the order of ``accounts``, each oldest first."
    )

    def account_of(self, t: Transaction) -> AccountInfo:
        return self.accounts[t.account_index].account if t.account_index < len(self.accounts) else self.account


class RecipeInfo(_Model):
    model_config = ConfigDict(
        json_schema_extra={
            "description": "Which recipe turned the source table into the common schema, and where it came from."
        }
    )
    id: str | None = None
    origin: str | None = Field(default=None, description="builtin | alias | model | manual")
    method: Literal["recipe", "alias", "model", "none"] = Field(
        default="none",
        description="recipe = stored recipe (no AI); alias = built from known header names; model = drafted",
    )
    saved: bool = False
    location: str | None = None
    revisions: int = 0
    columns: dict[str, str] = Field(default_factory=dict, description="Source header → standard field or 'extra'.")
    extra_columns: list[str] = Field(default_factory=list)


class NormalisationInfo(_Model):
    date_formats: dict[str, str] = Field(default_factory=dict)
    decimal_mark: str | None = None
    sign_convention: str | None = None
    currency_source: str | None = None
    source_order: Literal["ascending", "descending", "unknown"] = "unknown"


class BalanceCheck(_Model):
    links: int = 0
    breaks: int = 0
    pass_rate: float | None = None
    details: list[str] = Field(default_factory=list)


class DateCheck(_Model):
    model_config = ConfigDict(
        json_schema_extra={
            "description": "Dates the balance chain can't verify: order, value-date gap, statement period."
        }
    )
    checked: int = 0
    flagged: int = 0
    period_start: date | None = None
    period_end: date | None = None
    details: list[str] = Field(default_factory=list)


class Gate(_Model):
    name: str
    passed: bool
    applicable: bool = True
    detail: str = ""


class AccountQuality(_Model):
    model_config = ConfigDict(
        json_schema_extra={
            "description": (
                "The gates of one account of a file with several: names, counts and results. Details: the "
                "file's own gates."
            )
        }
    )
    index: int = Field(ge=0, description="Index into the report's ``accounts``. The file's gate details count from 1.")
    status: Literal["ok", "needs_review"]
    data_verified: bool = False
    rows: int = 0
    gates: list[Gate] = Field(default_factory=list)
    review_reasons: list[str] = Field(default_factory=list)
    balance_check: BalanceCheck = Field(default_factory=BalanceCheck)
    date_check: DateCheck = Field(default_factory=DateCheck)


class Quality(_Model):
    straight_through: bool = Field(
        default=False, description="North star per job: data_verified and bank_known — no human step needed."
    )
    data_verified: bool = Field(
        default=False,
        description="Rows found, no parse errors or failed pages, balance chain and date checks all pass.",
    )
    bank_known: bool = Field(default=False, description="The issuing bank was identified.")
    rows: int = 0
    parse_errors: int = 0
    error_rate: float = 0.0
    skipped_lines: int = Field(default=0, description="Balance/subtotal/section lines left out on purpose.")
    failed_pages: int = 0
    balance_check: BalanceCheck = Field(default_factory=BalanceCheck)
    date_check: DateCheck = Field(default_factory=DateCheck)
    gates: list[Gate] = Field(
        default_factory=list,
        description="rows_found, no_parse_errors, balance_chain, opening_plus_sum_is_closing, signs_verified, dates, "
        "row_count, all_pages_read, page_checks; for model-read images also input_quality (fails for a "
        "low-resolution or blurred page: its text cells cannot be verified) and ocr_cross_read (two readings of the "
        "page, from two renderings, agree).",
    )
    review_reasons: list[str] = Field(default_factory=list, description="Why the result needs a human look.")
    warnings: list[str] = Field(default_factory=list)
    estimated_quality: float | None = Field(
        default=None, description="0..1 estimate from balance pass rate and parse errors."
    )
    accuracy: float | None = Field(
        default=None, description="Cell accuracy vs ground truth; only when one was supplied."
    )
    accuracy_details: dict[str, Any] | None = None
    accounts: list[AccountQuality] = Field(
        default_factory=list,
        description="One per account of a file with several, else empty. The file's own gates pass when every "
        "account's do; its counts are sums.",
    )


class AgentAction(_Model):
    step: Literal["ocr_retry", "ocr_cross_read", "bank_detection", "recipe_draft"]
    model: str | None = None
    reason: str
    outcome: str
    seconds: float = 0.0


class ProcessMetadata(_Model):
    schema_version: str = SCHEMA_VERSION
    job_id: str = Field(description="Deterministic from file + options: a retried request gets the same id.")
    run_id: str = Field(description="Unique per execution.")
    idempotency_key: str
    trace_id: str | None = Field(default=None, description="Caller's trace id, for correlating logs across services.")
    interface: str | None = Field(default=None, description="Entry point: cli, api, mcp, ...")
    created: datetime
    status: Literal["ok", "needs_review", "failed"] = Field(
        default="ok", description="ok = every gate passed; needs_review = output with reasons; failed = no output"
    )
    error_code: str | None = None
    error: str | None = None
    input: InputInfo
    bank: BankInfo = Field(default_factory=BankInfo)
    models: ModelsInfo = Field(default_factory=ModelsInfo)
    timings: Timings = Field(default_factory=Timings)
    extraction: list[PageExtraction] = Field(default_factory=list)
    recipe: RecipeInfo = Field(default_factory=RecipeInfo)
    normalisation: NormalisationInfo = Field(default_factory=NormalisationInfo)
    quality: Quality = Field(default_factory=Quality)
    agent_actions: list[AgentAction] = Field(default_factory=list)
    environment: EnvironmentInfo


def report_json_schema() -> dict[str, Any]:
    return StatementReport.model_json_schema()


def metadata_json_schema() -> dict[str, Any]:
    return ProcessMetadata.model_json_schema()
