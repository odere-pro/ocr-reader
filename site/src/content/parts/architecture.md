---
description: "Site part 3: the path of a file, the results, the layers, the model call and the decisions."
tags: [design, docs]
timestamp: 2026-12-29T20:00:00Z
---

# Architecture

One core does the work, and each way in calls that core. Code reads a file when it can, and checks decide if you can trust the result.

## The path of one file

1. **Look at the file.** The app finds the real type from the content. It refuses a file that is too large or not safe to open.
2. **Read it.** Code reads tables and digital PDFs. The local model reads scans and photos.
3. **Understand the columns.** A saved recipe says which column is the date, the amount and the balance. With no recipe, the app tries known names, then asks the model.
4. **Check it.** The app checks the balance of each row, the totals, the dates and the row count.
5. **Write the result.** You get a report, a CSV file and a record of the run.

![The path of one file, from the caller to the report](../../../../docs/diagrams/data-flow.svg)

## Three possible results

| Result | What it means | What you do |
|---|---|---|
| `ok` | Every check passed | Use the report |
| `needs_review` | A check failed, or no check can prove a part | Read the reasons and compare the rows with the file |
| `failed` | The app could not make a report | Read the error code |

The old balance plus the amount must equal the new balance. One wrong digit breaks that chain. The chain proves amounts, but not a name or a description.

## When the model runs

| File | Model |
|---|---|
| CAMT.053, OFX, MT940 | Never |
| CSV, text, Excel, ODS | Only for a layout or a bank that the app does not know |
| Digital PDF | The same, and when a page fails a check |
| Scan or photo | Always |

After a new layout passes the checks, the app can save its recipe. Later files with that layout need no model. The report marks each row that the model read with `source: ai`.

## How long a parse takes

{{latency}}

## The core and the sidecar

In containers, the core reads files and has no way out to the network. A small second program, the sidecar, holds the only route to the local model.

![The core, the sidecar and the only route out](../../../../docs/diagrams/target-architecture.svg)

## The layers of the code

The rules about statements are in the center. They know nothing about files, databases or models. A check fails when code imports in the wrong direction.

![The layers and the import rules](../../../../docs/diagrams/module-layout.svg)

## One model call

The model gets one call at a time, with a time limit. The app does not repeat a failed call.

![One call to the model and its failure codes](../../../../docs/diagrams/model-call.svg)

## When the sidecar is down

A file that needs the model then fails with a fixed code. The app does not wait without end.

![What happens when the sidecar is down](../../../../docs/diagrams/sidecar-down.svg)

## The main decisions

| Decision | Why | Record |
|---|---|---|
| One local model, and check every result | A model can be wrong in a way that looks right | [ADR 0001](../../../../docs/adr/0001-model-and-architecture.md) |
| Code before the model | The same file gives the same answer each time | [ADR 0003](../../../../docs/adr/0003-deterministic-first.md) |
| Local only | Statements are private | [ADR 0004](../../../../docs/adr/0004-local-only-security.md) |
| One service for all interfaces | The command and the API must not disagree | [ADR 0006](../../../../docs/adr/0006-one-service-three-interfaces.md) |
| Limits are tests | Nobody notices a broken limit that no test checks | [ADR 0007](../../../../docs/adr/0007-quality-limits-as-tests.md) |
