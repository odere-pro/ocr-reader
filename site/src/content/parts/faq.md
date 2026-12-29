---
description: "Home page part 7: short answers for users, developers and reviewers."
tags: [design, docs]
timestamp: 2026-12-26T12:00:00Z
---

# Questions and short answers

The answers are short. The links go to the full text.

## If you want to use it

### Does it work with my bank?

It can, if the file has a table with dates and amounts. The app reads the layout, not only the bank. The bank formats CAMT.053, OFX and MT940 work without a model.

### Do I need a powerful computer?

Not for spreadsheets, CSV files and digital PDFs. For scans and photos, the project uses a MacBook Pro M1 with 32 GB of memory. The model takes 7.7 GB of it.

### Can I trust a result that says ok?

It means that every check passed. That is strong evidence, not a guarantee. The [results](#the-results-so-far) show how often a wrong row was marked `ok` in the tests.

### Why does my photo always need review?

No check can prove the names on a page with no text layer. The amounts can be right, but the app asks you to look.

## If you want to build with it

### Which interface do I choose?

Use the library in a Python app. Use the REST API from another language. Use the MCP server for an AI agent. All give the [same report](../../../../docs/interfaces.md).

### What happens when a file is bad?

You get a normal result with `status="failed"` and an [error code](../../../../docs/errors.md). Only a wrong setting raises an error.

### Can I use a different model?

The app uses one model, and each build needs a recorded test result before it can run. The [model guide](../../../../docs/models.md) explains how to test another build.

## If you want to review it

### Why does the AI not read everything?

Code is faster and gives the same answer each time. The [decision record](../../../../docs/adr/0003-deterministic-first.md) has the reasons.

### How do you know that a rule still holds?

Each row in the [list of limits](../../../../docs/limits.md) names the test that fails when the rule breaks.

### Is it finished?

No. This is version 0.1.0, and [some goals do not pass yet](#what-does-not-pass-yet).

### What is the license?

It is the MIT license. Read the [license text](../../../../LICENSE).
