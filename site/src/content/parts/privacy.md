---
description: "Home page part 5: what stays on the computer, what the app keeps and the main limits."
tags: [design, docs]
timestamp: 2026-12-26T12:00:00Z
---

# Your statements stay with you

The app is built to run offline. The code holds these rules, and tests check them.

## What stays on your computer

- **The model is local:** the app talks only to a model server on the same computer. It refuses cloud models and remote addresses.
- **The network is closed:** each command blocks connections to other computers.
- **Logs hold no statement text:** they hold counts, times and codes. On your computer, the run list also shows file names and bank names.

The project has one test route to an online model. It works only in test runs, and only with listed synthetic files.

## What the app keeps

- **The original file:** by default, only when the result is `failed` or `needs_review`, so you can compare. The setting `keep_files` changes that.
- **The report and the CSV:** in the output folder that you choose.
- **Saved recipes:** the layout of a file type, with a small sample for later tests.

## Protection against bad files

- **Text in a statement is not an order:** the app marks it as untrusted before the model sees it. This does not work in each case yet, see [what does not pass](#what-does-not-pass-yet).
- **The CSV is safe to open:** a cell that starts like a formula gets a mark, so a spreadsheet does not run it.
- **Large files are refused:** there are limits for size, pages and compressed content.

## Know the limits

| Limit | Value |
|---|---|
| File size | 50 MiB |
| PDF pages | 500 |
| Rows in a sheet | 100,000 |
| Model calls at one time | 1 |

- **No login:** the API and the dashboard have no password. They accept connections from your own computer only. For remote access, put your own gateway in front.
- **Open to your own programs:** any program that you run can use them while they are on.

The [security guide](../../../../docs/security.md) explains each protection. The [list of limits](../../../../docs/limits.md) names the test for each row.
