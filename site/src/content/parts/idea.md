---
description: "Home page part 1: the problem, the idea, the results and what does not pass yet."
tags: [design, docs]
timestamp: 2026-12-26T12:00:00Z
---

# Any bank statement in, one checked report out

ocr-reader reads a bank statement in almost any format. It gives you one clean table and says if you can trust it. Everything runs on your own computer.

## The problem

- **Each bank has its own file:** one gives a CSV, one gives a spreadsheet, one gives only a PDF. Column names, date formats and signs all differ.
- **Some statements are pictures:** a scan or a phone photo has no text to copy.
- **A wrong amount can stay hidden:** a tool that guesses gives you a table that looks right.
- **Statements are private:** not every person wants to send them to an online service.

## The idea

- **One result for every file:** each statement becomes the same report, with the same columns.
- **Code first:** plain code reads the file when it can. A local AI model reads only what code cannot, such as a photo.
- **Every result is checked:** the balances must add up from row to row. If the app cannot prove a part, the report says `needs_review` and tells you why.
- **Nothing leaves your computer:** the model runs locally, and the app refuses cloud models.

## Who it is for

- **People with statements from several banks:** they want one table for a budget or for their books.
- **Developers:** they need a statement reader in their own app. It can be a library, a command, a REST API or a server for AI agents.

## What it does not do

- **No advice:** it gives no budget, no categories and no financial advice.
- **No bank access:** it does not connect to your bank, and it cannot move money.
- **No hidden doubt:** a result with a failed check is never `ok`.

## The results so far

{{run}}

{{tiles}}

## What does not pass yet

{{failures}}

These numbers have no goal yet, but you must know them:

{{weak-spots}}

All test files are synthetic. Real statements can have layouts that the tests do not cover. You can read the [full results](../../../../eval/RESULTS.md) and a critical [review of the tests](../../../../docs/reviews/eval-quality.md).
