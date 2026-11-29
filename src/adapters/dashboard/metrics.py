"""The metrics of the overview: what each is, its kind (north star, input, counter) and its help text."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from adapters.dashboard.markup import fmt, pct

KIND_NAMES = {"north": "North star", "input": "Input metrics", "counter": "Counter metrics", "neutral": "Other"}


@dataclass(frozen=True)
class Tile:
    label: str
    kind: str
    tip: str
    keys: tuple[str, ...]
    share: bool = False

    def value(self, kpi: dict[str, Any]) -> str:
        show = pct if self.share else fmt
        return " / ".join(show(kpi.get(k)) for k in self.keys)


@dataclass(frozen=True)
class Card:
    title: str
    kind: str
    tip: str
    sql: str


TILES = (
    Tile(
        "Straight-through rate (north star)", "north",
        "Share of files that need no person: the numbers were checked and the bank is known. Higher is better.",
        ("straight_through_rate",), share=True,
    ),
    Tile(
        "Data verified", "input", "Share of files where balances and dates were checked and are right.",
        ("data_verified_rate",), share=True,
    ),
    Tile("Bank identified", "input", "Share of files where the bank was found.", ("bank_known_rate",), share=True),
    Tile("Jobs", "input", "How many files were read.", ("jobs",)),
    Tile("Transactions", "input", "How many rows were read from all files.", ("transactions",)),
    Tile("OCR pages", "input", "Pages that a model had to look at. They are the slow ones.", ("ocr_pages",)),
    Tile("Model calls", "input", "How often the local model was asked. Fewer is faster.", ("model_calls",)),
    Tile("Tokens in / out", "counter", "Text pieces the model read and wrote. Fewer is faster.",
         ("tokens_in", "tokens_out")),
    Tile("Model time (s)", "counter", "All seconds spent on the model, waiting for it included.", ("model_seconds",)),
    Tile(
        "Failure rate", "counter", "Share of files that gave no result at all. Lower is better.",
        ("failure_rate",), share=True,
    ),
    Tile(
        "Avg accuracy (scored runs)", "counter",
        "Share of values that match a known answer. Only files with a known answer count. Higher is better.",
        ("avg_accuracy",), share=True,
    ),
    Tile(
        "p95 job time (s)", "counter", "95 of 100 files are done within this many seconds. Lower is better.",
        ("p95_job_seconds",),
    ),
    Tile("Seconds per page", "counter", "Average time for one page. Lower is better.", ("seconds_per_page",)),
    Tile(
        "Unknown-bank rate", "counter", "Share of files where no bank was found. Lower is better.",
        ("unknown_bank_rate",), share=True,
    ),
    Tile("OCR retries", "counter", "Pages read again because the first try was not clean.", ("ocr_retries",)),
    Tile(
        "Rows skipped / parse errors", "counter", "Lines left out, and lines that could not be read.",
        ("skipped_lines", "parse_errors"),
    ),
    Tile("Date flags", "counter", "Dates that look wrong, for example out of order.", ("date_flags",)),
)  # fmt: skip

CARDS = (
    Card("Input mix", "input", "Which types of files come in, and how well each is read.", "SELECT * FROM v_input_mix"),
    Card(
        "Conversion method", "input", "How rows were found: by a saved recipe, by column names, or by the model.",
        "SELECT * FROM v_recipe_methods",
    ),
    Card("Recipes", "input", "Saved ways to read a layout, and how often each is used.",
         "SELECT * FROM v_recipes LIMIT 20"),
    Card("Banks", "input", "How many files of each bank, and how sure we are.", "SELECT * FROM v_banks"),
    Card("Errors", "counter", "Why files failed. The most common reason is first.", "SELECT * FROM v_errors"),
    Card("Models (per page)", "counter", "How long the model needs for a page, and how often it warns.",
         "SELECT * FROM v_models"),
    Card("Model calls by role", "counter", "What the model was asked for, its tokens and time. Empty after a reset.",
         "SELECT * FROM v_model_calls"),
    Card("Entry points", "neutral", "Where files come from: the command line, the API, MCP or the worker.",
         "SELECT * FROM v_interfaces"),
)  # fmt: skip
SERVICES_TIP = "The servers, and if each answered its last check."
PROGRESS_TIP = "Files being read right now. Open Progress to follow them."
DAILY_TIP = "Files for each day by result. The line is the straight-through rate."
RECENT_TIP = "The last files that were read. Click a run id for all about it."
