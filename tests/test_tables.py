import pytest

from adapters.models.local import clean_markdown
from domain.markdown_tables import find_tables, split_row

from .conftest import EXPECTED_MD


@pytest.mark.req("REQ-02")
def test_find_table_with_caption_and_bold():
    [table] = find_tables(EXPECTED_MD)
    assert table.header == ["Item", "2024", "2023"]
    assert table.rows[2] == ["Gross profit", "4,455", "4,070"]
    assert table.caption == "EUR thousands"
    assert table.ragged_rows == []


@pytest.mark.req("REQ-02")
def test_multiple_tables_and_text_between():
    md = "| a | b |\n|---|---|\n| 1 | 2 |\n\nSome text\n\n## Next\n| x | y | z |\n| - | - | - |\n| 3 | 4 | 5 |\n"
    tables = find_tables(md)
    assert [t.index for t in tables] == [1, 2]
    assert tables[1].caption == "Next"
    assert tables[1].rows == [["3", "4", "5"]]


@pytest.mark.req("REQ-02")
def test_escaped_pipe_and_br():
    assert split_row(r"| a \| b | line1<br>line2 |") == ["a | b", "line1 line2"]


@pytest.mark.req("REQ-02")
def test_ragged_rows_are_padded_and_flagged():
    [table] = find_tables("| a | b | c |\n|---|---|---|\n| 1 | 2 |\n| 1 | 2 | 3 |\n")
    assert table.ragged_rows == [1]


@pytest.mark.req("REQ-02")
def test_hr_is_not_a_table():
    assert find_tables("Text\n\n---\n\nMore") == []


@pytest.mark.req("REQ-02")
def test_clean_markdown():
    assert clean_markdown("```markdown\n# Hi\n```") == "# Hi\n"
    assert clean_markdown("<think>hmm</think>\n# Hi") == "# Hi\n"
    assert clean_markdown("   ") == ""


@pytest.mark.req("REQ-02")
def test_html_table_with_colspan_and_mixed_pipe_table():
    md = (
        "Intro\n\nKontoutdrag\n"
        "<table><tr><th>Reskontradatum</th><th>Text</th><th>Belopp</th></tr>\n"
        "<tr><td>2026-09-28</td><td>RÄNTA &amp; AVGIFT</td><td>-21 304,16</td></tr>\n"
        '<tr><td colspan="2">Summa</td><td>-1,00</td></tr></table>\n\n'
        "| a | b |\n|---|---|\n| 1 | 2 |\n"
    )
    html, pipe = find_tables(md)
    assert (html.index, pipe.index) == (1, 2)
    assert html.header == ["Reskontradatum", "Text", "Belopp"]
    assert html.rows[0] == ["2026-09-28", "RÄNTA & AVGIFT", "-21 304,16"]
    assert html.rows[1] == ["Summa", "", "-1,00"]
    assert html.caption == "Kontoutdrag"
    assert pipe.rows == [["1", "2"]]


@pytest.mark.req("REQ-02")
def test_grounding_markup_removed():
    raw = "<|ref|>table<|/ref|><|det|>[[1, 2, 3, 4]]<|/det|>\n<table><tr><td>x</td></tr></table>"
    assert clean_markdown(raw) == "<table><tr><td>x</td></tr></table>\n"


@pytest.mark.req("REQ-02")
def test_prompt_profiles():
    from adapters.models.prompts import get_profile

    assert get_profile("qwen3.5:latest").name == "default"
    assert "<untrusted_pdf_text_layer>" in get_profile("qwen3.5").user_prompt("text layer " * 20)
    assert get_profile("qwen3.5").user_prompt(None) == get_profile("qwen3.5").plain
    with pytest.raises(ValueError, match="Unknown prompt profile"):
        get_profile("qwen3.5", "glm-ocr")  # OCR-specialist prompts are gone (docs/adr/0001)


@pytest.mark.req("REQ-02")
def test_tab_separated_model_output_is_a_table():
    md = "Kontoutdrag\nDatum\tText\tBelopp\n2026-09-28\tICA\t-1,00\n2026-09-29\tLIDL\t-2,00\n\nslut"
    [t] = find_tables(md)
    assert t.header == ["Datum", "Text", "Belopp"]
    assert t.rows[1] == ["2026-09-29", "LIDL", "-2,00"]
    assert t.caption == "Kontoutdrag"
    assert find_tables("a\tb\nc\td\n") == []  # two lines are not a table


@pytest.mark.req("REQ-02")
def test_unescaped_pipe_in_description_is_rejoined():
    md = (
        "| Date | Description | Amount | Balance |\n|---|---|---|---|\n"
        "| 2026-09-01 | PAYPAL *SPOTIFY | REF 8821 | -99,00 | 1 000,00 |\n"
        "| 2026-09-02 | Coffee | -3,00 | 997,00 |\n"
    )
    [table] = find_tables(md)
    assert table.rows[0] == ["2026-09-01", "PAYPAL *SPOTIFY | REF 8821", "-99,00", "1 000,00"]
    assert table.ragged_rows == []
    assert len(table.repairs) == 1
    assert "row 1" in table.repairs[0]


@pytest.mark.req("REQ-02")
def test_extra_cells_not_rejoined_when_outer_columns_untyped():
    md = "| Date | Description | Amount |\n|---|---|---|\n| 2026-09-01 | a | b | c |\n"
    [table] = find_tables(md)
    assert table.ragged_rows == [1]
    assert table.repairs == []


@pytest.mark.req("REQ-02")
def test_html_table_drops_hidden_and_non_content():
    html = (
        "<table><tr><th>A</th><th>B</th></tr>"
        "<tr><td>1<script>evil()</script><style>x{}</style><!-- c --></td><td>2<svg><text>s</text></svg></td>"
        '<td hidden>H</td><td style="display: none">N</td></tr>'
        "<tr hidden><td>x</td><td>y</td></tr>"
        "<tr><td>3</td><td>4<template><b>t</b></template><noscript>ns</noscript></td></tr></table>"
    )
    [table] = find_tables(html)
    assert table.header == ["A", "B"]
    assert table.rows == [["1", "2"], ["3", "4"]]
    assert table.ragged_rows == []


@pytest.mark.req("REQ-02")
def test_html_colspan_is_capped():
    [table] = find_tables('<table><tr><th colspan="999999999">A</th></tr><tr><td>1</td></tr></table>')
    assert len(table.header) <= 64


@pytest.mark.req("REQ-02")
@pytest.mark.parametrize(
    "wrapper",
    [
        "<!-- {t} -->",
        "<template>{t}</template>",
        "<script>{t}</script>",
        "<noscript>{t}</noscript>",
        "<style>{t}</style>",
        "<svg>{t}</svg>",
        "<head>{t}</head>",
        '<div style="display: none">{t}</div>',
        "<div hidden><p>x</p>{t}</div>",
    ],
)
def test_tables_inside_hidden_or_non_content_wrappers_are_not_extracted(wrapper):
    hidden = "<table><tr><td>H</td></tr><tr><td>secret</td></tr></table>"
    visible = "<table><tr><td>A</td></tr><tr><td>1</td></tr></table>"
    tables = find_tables(f"{wrapper.format(t=hidden)}\n\n{visible}")
    assert [t.header for t in tables] == [["A"]]
    assert tables[0].line == 3


@pytest.mark.req("REQ-02")
def test_html_rowspan_cell_is_replicated_into_following_rows():
    [table] = find_tables(
        "<table><tr><th>Datum</th><th>Text</th><th>Belopp</th></tr>"
        '<tr><td rowspan="2">2026-09-28</td><td>A</td><td>1</td></tr>'
        "<tr><td>B</td><td>2</td></tr>"
        "<tr><td>2026-09-29</td><td>C</td><td>3</td></tr></table>"
    )
    assert table.rows == [
        ["2026-09-28", "A", "1"],
        ["2026-09-28", "B", "2"],
        ["2026-09-29", "C", "3"],
    ]
    assert table.ragged_rows == []


@pytest.mark.req("REQ-02")
def test_html_rowspan_is_capped():
    body = "".join("<tr><td>y</td></tr>" for _ in range(80))
    [table] = find_tables(f'<table><tr><td rowspan="999999999">x</td></tr>{body}</table>')
    assert sum(1 for r in table.rows if r[0] == "x") <= 64
    assert table.rows[-1] == ["y"]
