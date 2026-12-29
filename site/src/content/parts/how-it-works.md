---
description: "Home page part 2: the path of one file, the three results and when the model runs."
tags: [design, docs]
timestamp: 2026-12-26T12:00:00Z
---

# From a file to a report you can trust

Each file takes the same five steps. Plain code does each step when it can.

## The five steps

1. **Look at the file.** The app finds the real type from the content. It refuses a file that is too large or not safe to open.
2. **Read it.** Code reads tables and the text of a digital PDF. The local model reads scans and photos.
3. **Understand the columns.** A saved recipe says which column is the date, the amount and the balance. With no recipe, the app tries known column names. If both fail, the model suggests a recipe.
4. **Check it.** The app checks the balance of each row, the totals, the dates and the row count.
5. **Write the result.** You get a report, a CSV file and a record of what the app did.

![The path of one file, from the caller to the report](../../../../docs/diagrams/data-flow.svg)

## Three possible results

| Result | What it means | What you do |
|---|---|---|
| `ok` | Every check passed | Use the report |
| `needs_review` | A check failed, or no check can prove a part | Read the reasons and compare the rows with the file |
| `failed` | The app could not make a report | Read the error code |

A bad file does not stop your app. It gives a `failed` result with a fixed error code.

## How the numbers are proved

A statement often prints a balance after each transaction. The old balance plus the amount must equal the new balance. One wrong digit breaks that chain, so the app sees it.

This check proves amounts. It cannot prove a name or a description. That is why a page with no text layer goes to review after the model reads it.

## When the AI model runs

| File | Model |
|---|---|
| CAMT.053, OFX, MT940 | Never |
| CSV, text, Excel, ODS | Only for a layout or a bank that the app does not know |
| Digital PDF | The same, and when a page fails a balance or date check |
| Scan or photo | Always |

After a new layout passes the checks, the app can save its recipe. Later files with the same layout need no model.

The report marks each row that the vision model read with `source: ai`. All other rows have `source: code`.
