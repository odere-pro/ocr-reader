"""Per-cell vote over a page's readings. The reported text cell is the strict majority of the full-page
reading, the zoomed bands, an unkept retry and, only while a cell is tied, the native bitmap (below 160 dpi) and one
rescaled reading. A vote never clears a page: ``ocr_cross_read`` fails on every cell the readings disagreed on."""

from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any, cast

import pytest

from application.ports import OCRResult, PageImage
from application.settings import EngineSettings
from application.zoom_read import ZoomRead
from domain.document import DocPage, SourceTable
from domain.errors import ModelCallFailed
from domain.gates import band_key, band_tables, cross_read_gate, vote_key, vote_problems
from domain.input_quality import PageQuality
from domain.mapping import ColumnMapping
from domain.reading_vote import same_rows, vote
from domain.recipe import Recipe, RecipeColumn, apply_recipe, fingerprint_for

from .test_use_case import GOOD_MD

CIRKLE_MD = GOOD_MD.replace("TEST & GRILL DEMO", "CIRKLE K 4711")
CIRCLE_MD = GOOD_MD.replace("TEST & GRILL DEMO", "CIRCLE K 4711")
OTHER_MD = GOOD_MD.replace("TEST & GRILL DEMO", "CIRCIE K 4711")
WITHOUT_ROW_3 = GOOD_MD.replace("| 2026-09-29 | 2026-09-28 | TEST & GRILL DEMO | -109,00 | 86 586,84 |\n", "")
HEADER = ["Reskontradatum", "Transaktionsdatum", "Text", "Belopp", "Saldo"]


def t(markdown: str) -> list[SourceTable]:
    return band_tables(markdown, 1)


def text_of_row_3(tables: list[SourceTable]) -> str:
    return tables[0].rows[2][2]


# ------------------------------------------------------------------ the vote (domain)


@pytest.mark.req("REQ-05")
def test_unanimous_readings_change_nothing():
    v = vote(t(CIRKLE_MD), {"zoom": t(CIRKLE_MD)})
    assert (v.disagreements, v.tied) == ([], False)
    assert v.tables == t(CIRKLE_MD)


@pytest.mark.req("REQ-05")
def test_two_readings_that_disagree_tie_and_keep_the_page():
    v = vote(t(CIRCLE_MD), {"zoom": t(CIRKLE_MD)})
    assert v.tied
    assert text_of_row_3(v.tables) == "CIRCLE K 4711"
    assert v.disagreements == ["table 1 row 3 column 3: page 'CIRCLE K 4711', zoom 'CIRKLE K 4711' → tie, page kept"]


@pytest.mark.req("REQ-05")
def test_the_strict_majority_is_reported_and_the_disagreement_kept():
    v = vote(t(CIRCLE_MD), {"zoom": t(CIRKLE_MD), "native": t(CIRKLE_MD)})
    assert not v.tied
    assert text_of_row_3(v.tables) == "CIRKLE K 4711"  # the printed fictional name: no brand spelling is preferred
    assert v.disagreements == [
        "table 1 row 3 column 3: page 'CIRCLE K 4711', zoom 'CIRKLE K 4711', native 'CIRKLE K 4711' → 'CIRKLE K 4711'"
    ]


@pytest.mark.req("REQ-05")
def test_a_plurality_is_not_a_majority():
    v = vote(t(CIRCLE_MD), {"zoom": t(CIRKLE_MD), "native": t(OTHER_MD), "retry": t(CIRKLE_MD)})
    assert v.tied  # 2 of 4
    assert text_of_row_3(v.tables) == "CIRCLE K 4711"


@pytest.mark.req("REQ-05")
def test_whitespace_alone_is_agreement():
    v = vote(t(CIRKLE_MD), {"zoom": t(CIRKLE_MD.replace("CIRKLE K 4711", "CIRKLE  K 4711"))})
    assert v.disagreements == []


@pytest.mark.req("REQ-05")
def test_money_and_the_booking_date_are_never_voted():
    """They align the rows (the balance chain checks the money); a misread amount still aligns on date and balance."""
    other = GOOD_MD.replace("-109,00", "-190,00")
    v = vote(t(GOOD_MD), {"zoom": t(other), "native": t(other)})
    assert v.disagreements == []
    assert v.tables == t(GOOD_MD)


@pytest.mark.req("REQ-05")
def test_the_value_date_is_voted():
    other = GOOD_MD.replace("| 2026-09-29 | 2026-09-28 |", "| 2026-09-29 | 2026-09-27 |")
    v = vote(t(GOOD_MD), {"zoom": t(other), "native": t(other)})
    assert v.tables[0].rows[2][1] == "2026-09-27"


@pytest.mark.req("REQ-05")
def test_a_reading_without_the_row_abstains():
    v = vote(t(CIRCLE_MD), {"zoom": t(CIRKLE_MD), "native": t(WITHOUT_ROW_3)})
    assert v.tied
    v = vote(t(CIRCLE_MD), {"zoom": t(CIRKLE_MD), "native": t(WITHOUT_ROW_3), "retry": t(CIRKLE_MD)})
    assert text_of_row_3(v.tables) == "CIRKLE K 4711"


@pytest.mark.req("REQ-05")
def test_rows_of_two_bands_count_as_one_reading_and_summary_lines_are_not_voted():
    head, rows = CIRKLE_MD.split("|---:|\n", 1)
    lines = rows.splitlines(keepends=True)
    top = head + "|---:|\n" + "".join(lines[:2])
    bottom = "| " + lines[1].strip()[2:] + "\n|---|---|---|---:|---:|\n" + lines[2]  # no printed header
    total = "|  |  | Utgående saldo |  | 86 586,84 |\n"
    v = vote(t(CIRCLE_MD + total), {"zoom": [*t(top), *t(bottom + total.replace("Utgående", "Utgaende"))]})
    assert v.disagreements == ["table 1 row 3 column 3: page 'CIRCLE K 4711', zoom 'CIRKLE K 4711' → tie, page kept"]


@pytest.mark.req("REQ-05")
def test_a_kept_retry_is_the_same_reading():
    assert same_rows(t(GOOD_MD), t(GOOD_MD.replace("RÄNTA TESTLÅN", "RÄNTA  TESTLÅN")))
    assert not same_rows(t(CIRCLE_MD), t(CIRKLE_MD))


# ------------------------------------------------------------------ the readings (ZoomRead)


@dataclass
class Reader:
    renders: list[int | None] = field(default_factory=list)

    def render_bands(self, data: bytes, filename: str, page: int) -> list[PageImage]:
        return [PageImage(page, b"band", tag="band-0")]

    def render_page(self, data: bytes, filename: str, page: int, *, dpi: int | None = None) -> PageImage | None:
        self.renders.append(dpi)
        return PageImage(page, b"rendered")


class Host(ZoomRead):
    """The stage mixin alone: scripted readings by rendering tag."""

    def __init__(self, script: dict[str, Any]) -> None:
        self.script, self.tags = script, []
        self.reader = Reader()  # type: ignore[assignment]
        self.settings = EngineSettings(model="vis")

    def _check(self, job: Any) -> None:
        pass

    def _ocr_once(
        self, job: Any, image: PageImage, repair: Any = None
    ) -> tuple[OCRResult, list[SourceTable], list[str]]:
        self.tags.append(image.tag)
        item = self.script[image.tag]
        if isinstance(item, Exception):
            raise item
        return OCRResult(markdown=item, model="vis", seconds=0.5, prompt_tokens=100), [], []


def job(**debug: str) -> Any:
    return SimpleNamespace(
        debug=dict(debug), meta=SimpleNamespace(agent_actions=[]), model="vis", data=b"", filename="x"
    )


def page(dpi: float, upscaled_to: int = 2000) -> PageImage:
    return PageImage(1, b"page", quality=PageQuality(dpi=dpi, sharpness=0.6, contrast=200, upscaled_to=upscaled_to))


@pytest.mark.req("REQ-05")
def test_readings_that_agree_cost_no_extra_call():
    host, j = Host({"band-0": CIRKLE_MD}), job()
    assert host._zoom_read(j, page(150), t(CIRKLE_MD)) == t(CIRKLE_MD)
    assert host.tags == ["band-0"]
    assert vote_key(1) not in j.debug


@pytest.mark.req("REQ-05")
def test_below_160_dpi_a_tie_is_broken_by_the_native_reading():
    host, j = Host({"band-0": CIRKLE_MD, "native": CIRKLE_MD}), job()
    voted = host._zoom_read(j, page(150), t(CIRCLE_MD))
    assert host.tags == ["band-0", "native"]
    assert cast(Reader, host.reader).renders == [150]  # its own resolution: not upscaled
    assert text_of_row_3(voted) == "CIRKLE K 4711"
    assert j.debug["debug/native-001.md"] == CIRKLE_MD
    assert "zoom 'CIRKLE K 4711', native 'CIRKLE K 4711' → 'CIRKLE K 4711'" in j.debug[vote_key(1)]
    assert "2 cell(s)" not in j.meta.agent_actions[-1].outcome
    assert "1 cell(s) differ over 3 reading(s); majority kept" in j.meta.agent_actions[-1].outcome


@pytest.mark.req("REQ-05")
def test_a_tie_left_by_the_native_reading_gets_one_rescaled_reading():
    host, j = Host({"band-0": CIRKLE_MD, "native": WITHOUT_ROW_3, "retry": CIRKLE_MD}), job()
    voted = host._zoom_read(j, page(150), t(CIRCLE_MD))
    assert host.tags == ["band-0", "native", "retry"]
    assert cast(Reader, host.reader).renders == [150, 300]  # then retry_dpi
    assert text_of_row_3(voted) == "CIRKLE K 4711"


@pytest.mark.req("REQ-05")
def test_from_160_dpi_the_tie_break_is_the_rescaled_reading_only():
    host, j = Host({"band-0": CIRKLE_MD, "retry": OTHER_MD}), job()
    voted = host._zoom_read(j, page(300, upscaled_to=0), t(CIRCLE_MD))
    assert host.tags == ["band-0", "retry"]
    assert text_of_row_3(voted) == "CIRCLE K 4711"  # three values: still a tie, the page's value stays
    assert "tie left" in j.meta.agent_actions[-1].outcome


@pytest.mark.req("REQ-05")
def test_a_page_read_once_is_left_as_it_is():
    """The zoom skip keeps its saving: a 68 dpi photo is not zoomed, and with one reading there is nothing to vote."""
    host, j = Host({}), job()
    assert host._zoom_read(j, page(68), t(CIRCLE_MD)) == t(CIRCLE_MD)
    assert host.tags == []


@pytest.mark.req("REQ-05")
def test_an_unkept_retry_votes_and_a_kept_one_does_not():
    host, j = Host({"native": CIRKLE_MD}), job(**{"debug/retry-001.md": CIRKLE_MD})
    voted = host._zoom_read(j, page(68), t(CIRCLE_MD))
    assert host.tags == ["native"]  # the page was retried: no second rescaled reading
    assert text_of_row_3(voted) == "CIRKLE K 4711"
    host, j = Host({}), job(**{"debug/retry-001.md": CIRCLE_MD})
    assert host._zoom_read(j, page(68), t(CIRCLE_MD)) == t(CIRCLE_MD)
    assert host.tags == []


@pytest.mark.req("REQ-05")
def test_a_failed_tie_break_keeps_the_page_value():
    host, j = Host({"band-0": CIRKLE_MD, "native": ModelCallFailed("timed out"), "retry": ModelCallFailed("x")}), job()
    voted = host._zoom_read(j, page(150), t(CIRCLE_MD))
    assert text_of_row_3(voted) == "CIRCLE K 4711"
    assert any("native reading failed: timed out" in a.outcome for a in j.meta.agent_actions)
    assert j.debug[vote_key(1)]  # still recorded: the gate fails


# ------------------------------------------------------------------ the gate: a vote never clears a page


def _run(markdown: str) -> Any:
    columns = [
        RecipeColumn(source=HEADER[0], field="booking_date", date_format="%Y-%m-%d"),
        RecipeColumn(source=HEADER[1], field="value_date", date_format="%Y-%m-%d"),
        RecipeColumn(source=HEADER[2], field="description"),
        RecipeColumn(source=HEADER[3], field="amount"),
        RecipeColumn(source=HEADER[4], field="balance"),
    ]
    recipe = Recipe(id="test-vote-abc", fingerprint=fingerprint_for("image", HEADER), columns=columns, decimal_mark=",")
    run = apply_recipe(t(markdown), recipe)
    assert run is not None
    return run


@pytest.mark.req("REQ-05")
def test_ocr_cross_read_fails_on_a_voted_cell_even_where_the_page_now_matches_the_zoom():
    run, pages = _run(CIRKLE_MD), [DocPage(number=1, method="ocr", tables=t(CIRKLE_MD))]
    debug = {band_key(1, 0): CIRKLE_MD}
    assert cross_read_gate(run, pages, debug).passed
    debug[vote_key(1)] = "table 1 row 3 column 3: page 'CIRCLE K 4711', zoom 'CIRKLE K 4711', native 'CIRKLE K 4711'\n"
    gate = cross_read_gate(run, pages, debug)
    assert not gate.passed
    assert "page 1: readings differ, table 1 row 3 description: page 'CIRCLE K 4711'" in gate.detail


@pytest.mark.req("REQ-05")
def test_a_page_without_a_zoom_lists_its_vote_too():
    run, pages = _run(CIRKLE_MD), [DocPage(number=1, method="ocr", tables=t(CIRKLE_MD))]
    gate = cross_read_gate(run, pages, {vote_key(1): "table 1 row 3 column 3: page 'A', retry 'B'\n"})
    assert "page 1: no zoomed reading" in gate.detail
    assert "readings differ, table 1 row 3 description: page 'A', retry 'B'" in gate.detail


@pytest.mark.req("REQ-05")
def test_vote_problems_name_the_column_by_its_field_when_the_mapping_is_known():
    debug = {vote_key(2): "table 1 row 1 column 2: page 'a', zoom 'b' → tie, page kept\n"}
    mapping = ColumnMapping(header=HEADER, targets=["booking_date", "value_date", "description", "amount", "balance"])
    assert vote_problems(debug, 2) == [
        "page 2: readings differ, table 1 row 1 column 2: page 'a', zoom 'b' → tie, page kept"
    ]
    assert vote_problems(debug, 2, mapping)[0].startswith("page 2: readings differ, table 1 row 1 value_date: page")
