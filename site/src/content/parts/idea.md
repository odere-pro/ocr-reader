---
description: "Site part 1: the idea, the results and what does not pass yet."
tags: [design, docs]
timestamp: 2026-12-29T20:00:00Z
---

# Idea and results

ocr-reader turns a bank statement into one checked table, and it works for files that code can read. Scans and photos still need your review.

## The problem

- **Each bank has its own file:** one gives a CSV, one gives a spreadsheet, one gives only a PDF.
- **Some statements are pictures:** a scan or a phone photo has no text to copy.
- **A wrong amount can stay hidden:** a tool that guesses gives you a table that looks right.
- **Statements are private:** not every person wants to send them to an online service.

## The idea

- **One result for every file:** each statement becomes the same report, with the same columns.
- **Code first:** plain code reads the file when it can. A local AI model reads only what code cannot, such as a photo.
- **Every result is checked:** the balances must add up from row to row. If the app cannot prove a part, the report says `needs_review` and tells you why.
- **Nothing leaves your computer:** the model runs locally, and the app refuses cloud models.

## What it does not do

- **No advice:** it gives no budget, no categories and no financial advice.
- **No bank access:** it does not connect to your bank, and it cannot move money.
- **No hidden doubt:** a result with a failed check is never `ok`.

## The results so far

{{run}}

{{tiles}}

The part [Data](data.md) has each measured value and each test case.

## What does not pass yet

{{failures}}

These values have no goal yet, but you must know them:

{{weak-spots}}

> [!WARNING]
> All test files are synthetic. A real statement can have a layout that no test covers. The [review of the tests](../../../../docs/reviews/eval-quality.md) lists the gaps.
