---
description: "ADR 0001: one local model, a recipe for each format, and a check of each result."
tags: [adr, docs]
timestamp: 2026-12-06T22:22:04Z
---

# ADR 0001: One local model, recipes per format, verify everything

## Status

Accepted (2026-11-28)

## Context

- **Problem:** bank statements arrive as CSV, spreadsheets, XML, digital PDFs, scans and phone photos.
- **Constraints:** run offline on one laptop, give the same output for the same input, and stay testable.
- **Structured files:** a benchmark parsed every structured sample correctly with rules alone, in under a second.
- **Images:** they need a vision model. Candidates differed in silent errors, repeatability and valid JSON.
- **Winner:** one mid-size model had zero silent errors, repeatable output and valid JSON. Larger and faster builds did not.
- **OCR-only models:** they returned text without table structure.

## Decision

- **Rules for structure:** we will parse structured formats with deterministic code. Bank exchange formats never call a model.
- **One model:** we will use one local vision-language model for image reading and text tasks, with no fallback model.
- **Model proposes, code decides:** we will take a table or a recipe from the model as data. Code parses, runs and checks it.
- **Recipes are data:** we will keep one declarative file per format and run it with a fixed, tested engine. The model never writes code.
- **Learn once:** we will run a known format with its stored recipe and no model. An unknown format gets a drafted recipe with capped revisions.
- **Save only on pass:** we will store a recipe only after it passes every gate, together with a regression sample.
- **Gates on every result:** we will check balance chain, totals, dates and row count. Anything unproven is "needs review", never "ok".
- **Two flags:** we will report "data verified" and "bank known" separately.

## Consequences

- **Fast repeats:** a known format parses in under a second. Images take about a minute per page.
- **First-file cost:** the first file of a new format costs model calls.
- **Known limit:** gates check numbers, not text. They do not catch a misread letter in a payee name.
- **Revisit when:** a better model of the same size appears, faster builds become repeatable, or real statements show a gap.
