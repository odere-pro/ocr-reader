---
description: "Glossary: the abbreviations that the docs use and that the style check accepts."
tags: [spec, docs]
timestamp: 2026-12-12T00:59:29Z
---

# Glossary

This file lists the abbreviations that the ocr-reader docs use. The STE check reads this file. Each term here counts as explained. `[lints] ste_glossary` in `devkit.toml` holds the same terms for the `lint_style` gate. A test keeps the two lists equal.

## Terms
| Term | Meaning |
|---|---|
| ADR | Architecture decision record, a file in `docs/adr/` |
| AGENTS | The `AGENTS.md` file of a folder, with the rules for agents |
| BB | Budget Buddy, the host app that reads files through the worker |
| BIC | Bank identifier code |
| CAMT | Cash management message, the ISO 20022 XML statement (CAMT.053) |
| CSV | Comma-separated values |
| GB | Gigabyte |
| GPU | Graphics processing unit |
| IBAN | International bank account number |
| ISO | International Organization for Standardization |
| KPI | Key performance indicator |
| MB | Megabyte |
| MCP | Model Context Protocol |
| MIT | The MIT licence |
| MLX | The Apple machine-learning framework for Apple silicon |
| NBSP | Non-breaking space |
| OCR | Optical character recognition |
| ODS | OpenDocument spreadsheet |
| OFX | Open Financial Exchange; QFX is its Quicken form |
| PII | Personal data that can identify a person |
| PWA | Progressive web app |
| QFX | Quicken Financial Exchange, the Quicken form of OFX |
| README | The `README.md` file of a folder |
| SEB | Skandinaviska Enskilda Banken, a Swedish bank |
| SEK | Swedish krona |
| SHA | Secure hash algorithm |
| SKILL | The `SKILL.md` file of an agent skill |
| STE | Simplified Technical English, the writing standard of `docs/STYLE.md` |
| TOML | Tom's Obvious Minimal Language, the settings file format |
| TXT | A plain text file |
| WAL | Write-ahead log of SQLite |
| XLS | Excel spreadsheet |
| ZIP | The ZIP archive file format |

## Project words
These words keep their project meaning. `[lints] ste_keep` in `devkit.toml` lists the same words, so the STE check accepts them. A test keeps the two lists equal.

| Word | Meaning |
|---|---|
| action | A dashboard button that asks a server to start or stop, or a step that changes something at a bank |
| balance | The money on an account at one date, printed on a statement |
| block | A fenced code block or a prose block of a Markdown file, or to stop a connection |
| break | A row where the balance chain does not hold |
| chain | The balance chain: each opening balance plus the row amounts equals the next balance |
| check | A test, a lint or a gate that passes or fails, such as `make check` |
| command | A CLI command, a `make` target or a shell command |
| control | The control volume and control files of the dashboard container, or a control character |
| drift | A difference from a stored snapshot or from the product idea (`drift.py`) |
| edge | The `edge` container that forwards bytes to the published network |
| empty | A value with no characters or a list with no items |
| engine | The recipe engine or the container engine |
| example | One case that shows a rule, or the `ocr-reader.toml.example` file |
| exchange | Part of the name Open Financial Exchange (OFX) |
| job | One parse request with its `job_id`, from the API, MCP or the worker |
| line | A line of a file, a log line or an audit line |
| link | A Markdown or web link |
| lookup | A DNS lookup or a search in a fixed table |
| output | What a command, a stage or a model returns |
| path | A file system path |
| pending | A bank row that is not booked yet |
| preamble | The rows above the table header of a bank file |
| recipe | A TOML file that maps one bank file layout to the common schema |
| sample | A file in `samples/`, or the cells that a model sees |
| site | The public website of the repo, built from `site/` |
| status | The `status` field of a result: `ok`, `needs_review` or `failed` |
| tag | A container image tag, a front matter tag or an XML or HTML tag |
| task | A piece of work in a plan or a task list |
