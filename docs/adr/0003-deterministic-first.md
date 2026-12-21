---
description: "ADR 0003: code first, and a model call only in bounded cases."
tags: [adr, docs]
timestamp: 2026-12-06T22:22:04Z
---

# ADR 0003: Deterministic first, bounded model use

## Status

Accepted (2026-11-29)

## Context

- **Problem:** a model is slow, can be wrong, and obeys instructions that sit in the text of a document.
- **Need:** the same file gives the same rows, and a known format needs no model call.
- **Reach:** only images, pages without a text layer and unknown layouts need a model. Bank exchange formats never do.
- **Tasks:** besides reading images, the model has two text tasks: naming the bank and drafting a recipe.

## Decision

- **Rules first:** we will try stored recipes and rules before any model call. Rules name the bank when their confidence clears a fixed threshold.
- **Opt out:** we will turn off every model text task with one setting.
- **Checked answers:** we will accept a bank name only if it appears in the document or matches a rule. A drafted recipe must pass the gates.
- **Schema-bound calls:** we will set a JSON schema and the most repeatable sampling on every text call.
- **Untrusted input:** we will mask account and card numbers, and wrap document text in delimiters with control characters stripped.
- **Capped loops:** we will allow one revision of a bank name and one re-read of a page. Recipe revisions stop at a fixed number.
- **Keep only gains:** we will keep a re-read only if it reduces the page's problems.

## Consequences

- **Cost:** the first file of a layout costs model calls. After the app saves its recipe, later files of that layout cost none.
- **Extra read:** the app also cross-reads an image-only page from a second rendering. The app reads a tied cell again, up to a fixed limit. These reads sit outside the retry limit.
- **Residual risk:** masking and delimiters reduce prompt injection but do not rule it out. The gates are the final check.
- **Revisit when:** someone proposes a third model task.

## Enforcement

| Rule | Gate | Fails when |
|---|---|---|
| Rules first | `tests/test_bank_file_report.py::test_mt940_unknown_iban_never_calls_model` | A bank exchange file calls a model |
| Known layout, no model | `src/adapters/recipes/tests/test_recipes.py::test_every_fixture_format_runs_from_a_builtin_recipe_without_a_model` | A fixture format with a built-in recipe calls a model |
| Learn once | `src/adapters/recipes/tests/test_recipes.py::test_held_out_format_drafts_once_then_runs_without_a_model` | The second file of a new layout calls a model again |
| Untrusted input | `src/adapters/models/tests/test_prompt_guardrails.py::test_recipe_prompt_is_fenced_masked_and_capped` | A recipe prompt holds unmasked numbers, has no fence or is not capped |
| Capped loops | `tests/test_use_case.py::test_scanned_pdf_balance_break_is_reread_once_at_higher_dpi`, `tests/test_use_case.py::test_recipe_failing_every_revision_needs_review_with_reasons` | A page is read again more than once, or the recipe revisions do not stop |
