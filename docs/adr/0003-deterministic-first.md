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
- **Capped loops:** we will allow one revision of a bank name, a fixed number of recipe revisions, and one re-read of a page.
- **Keep only gains:** we will keep a re-read only if it reduces the page's problems.

## Consequences

- **Cost:** the first file of a layout costs model calls. Later files of that layout cost none once its recipe is saved.
- **Extra read:** an image-only page is also cross-read from a second rendering. A tied cell is read again, up to a fixed limit. These reads sit outside the retry limit.
- **Residual risk:** masking and delimiters reduce prompt injection but do not rule it out. The gates are the final check.
- **Revisit when:** a third model task is proposed.
