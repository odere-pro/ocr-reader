from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import replace

from domain.document import DocPage
from domain.document.table_checks import Cell, check_numbers
from domain.gates.chain_proof import proven_cells
from domain.recipe import Recipe, RecipeRun
from domain.report import AgentAction, PageExtraction


def record_reread(extraction: list[PageExtraction], debug: dict[str, str], page: DocPage, markdown: str) -> None:
    debug[f"debug/page-{page.number:03d}.md"] = markdown
    entry = PageExtraction(
        page=page.number,
        method=page.method,
        model=page.model,
        seconds=page.seconds,
        attempts=page.attempts,
        tables=len(page.tables),
        rows=sum(len(t.rows) for t in page.tables),
        warnings=page.warnings,
    )
    for i, e in enumerate(extraction):
        if e.page == page.number:
            extraction[i] = entry
            return
    extraction.append(entry)


def _unproven_warnings(page: DocPage, text: str, proven: Collection[Cell]) -> list[str]:
    again: dict[str, list[str]] = {}
    for t in page.tables:
        for old in check_numbers([t], text):
            again[old] = check_numbers([t], text, frozenset(proven))
    return [new for w in page.warnings for new in again.get(w, [w])]


def clear_proven(
    pages: list[DocPage],
    extraction: list[PageExtraction],
    actions: list[AgentAction],
    texts: Mapping[int, str],
    run: RecipeRun,
    recipe: Recipe,
    repaired: Collection[int],
) -> bool:
    changed = False
    for idx, page in enumerate(pages):
        if page.number not in repaired or not texts.get(page.number):
            continue
        proven = proven_cells(run, recipe, pages, texts, page.number)
        warnings = _unproven_warnings(page, texts[page.number], proven)
        if warnings == page.warnings:
            continue
        pages[idx], changed = replace(page, warnings=warnings), True
        for i, e in enumerate(extraction):
            if e.page == page.number:
                extraction[i] = e.model_copy(update={"warnings": warnings})
        last = max(i for i, a in enumerate(actions) if a.reason.startswith(f"page {page.number}: "))
        outcome = (
            f"{actions[last].outcome}; {len(proven)} cell(s) not in the PDF text layer proven by the balance chain"
        )
        actions[last] = actions[last].model_copy(update={"outcome": outcome})
    return changed
