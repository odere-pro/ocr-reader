---
description: "Budget Buddy integration: how the host app reads a dropped file through ocr-reader."
tags: [design, docs]
timestamp: 2026-12-06T22:22:04Z
---

# Budget Buddy integration

How Budget Buddy (BB) reads any dropped file through ocr-reader. BB stays a PWA on the Mac. No BB code is in this repo.

## Quickstart

```bash
make image build
uv run pytest -q src/domain/kernel/report/tests/test_schema_v2.py -k permanent_ids   # BB's ids from report 3.0
docker/run-worker.sh                                        # what BB starts; frames on stdin
```

## Flow

```text
drop zone -> BB source port -> ocr-reader adapter -> docker/run-worker.sh -> report 3.0
                                      |                                         |
                               ParseReport <- mapper (aliases account numbers) <-+
```

- **Drop zone:** checks the size only. ocr-reader decides the type from the bytes.
- **One adapter:** BB's port gets one more adapter. The rest of BB does not change.
- **Separate processes:** both repos have a top-level package `domain`. Never install one into the other.
- **No network:** the adapter starts a process and opens no socket, so BB's local-only test still passes.

## Field map

| BB | Report 3.0 |
|---|---|
| bank name | pinned in BB by `bank.key`, for example `seb` is `SEB`. An unpinned bank is `unknown_layout` |
| currency | only SEK. Another one is `unreadable` |
| date | Handelsbanken: `value_date`. SEB: `booking_date` |
| booked, value | `booking_date`, `value_date` |
| description | `description_raw`, stripped, account numbers aliased by BB |
| amount, balance | `amount`, `balance`: exact decimals, as printed |
| reference in the id | `bank_reference` |
| account of a row | `accounts[account_index].account`: alias of `number` or `iban`, made in the mapper. The number goes no further |
| raw, header | `raw`, `source_columns`. BB aliases the numbers in `raw` |
| pending rows | `pending_rows`, of the file or per entry of `accounts` |
| layout | `bank.key` and `file_type`, so no text of the file |

- **CSV reply:** BB sets the option `reply` to `csv` and reads `csv`, `metadata`, `source_columns` and `pending_rows`. The default reply stays `report`. An older image refuses the option. See [container.md](container.md#worker-protocol).
- **CSV field map:** the columns below come from the CSV reply. Undo the quote on each text cell first.

| BB | CSV column |
|---|---|
| bank key | `bank_key` |
| description in the id | `description_raw` |
| account number, before aliasing | `account_number` |
| raw cells | `raw`: a JSON list with one cell per `source_columns` entry |

- **Permanent ids:** BB hashes bank, date, description, amount, balance and reference. An id never changes.
- **Plain SEB CSV:** `Datum;Valuta;Text;Belopp;Saldo` names no bank, so `bank.key` is null. BB knows only SEB uses it and maps that exact `source_columns` to `SEB`. A column only one bank prints names it too.
- **Occurrence:** BB numbers rows with equal ids itself, in file order. It restores that order from `source_page` and `source_row`.
- **Several accounts:** `accounts` has one entry per account and currency. Import all of them, or only those `ok` in `metadata.quality.accounts`.
- **`needs_review`:** BB shows the failed gates in its own words and asks. It never merges it silently.

## Error map

| ocr-reader | BB |
|---|---|
| `unsupported_file` | `not_export` |
| `no_table_found`, `mapping_failed` | `unknown_layout` |
| `model_unavailable`, `model_error` | `needs_scan_reader` |
| `encrypted_file`, `empty_file`, `file_too_large`, `ocr_failed`, other document codes | `unreadable` |
| no Docker, no image, a worker that ends twice, another schema version, `configuration`, `storage_error`, `invalid_request`, `untrusted_server` | `reader_unavailable`: the run stops and can be retried, the file is not skipped |

## State in BB

Branch `claude/ocr-reader-source` of the Budget Buddy repo. The owner lands it.

1. **Adapter:** client, checked answer, mapper and contract tests against `report.v2.0.json` and `report.v3.0.json`.
2. **Id parity:** BB's golden file, its 12 statement layouts and 11 boundary-case files give the same values. These are ids, accounts, dates, pending counts and headers. `make reader-test` in BB asks the real worker.
3. **Default:** every file no owner layout claims. The Handelsbanken and SEB parsers are gone. Both stay listed as built-ins that the worker reads.
4. **Owner layouts:** still read by BB's tabular code. Retiring them removes a user feature, so the owner decides.
5. **Dashboard:** set `BUDGET_BUDDY_READER_COMMAND` to the absolute path of `docker/run-worker-logged.py` to show BB's runs. The API must be on port 8000.

## Open items

- **Scans:** need the model on the host. The containers have none.
- **BB in a container:** it has no Docker command, so it uses the socket of `compose.worker.yaml`. See [container.md](container.md#worker-protocol).
- **Pending rows:** they pass only when the booked balance chain is proven. Their own balances must continue it, or none prints one. Their dates do not count. Else `rows_left_out` fails.

## See also

- **Protocol and flags:** [container.md](container.md)
- **Schema:** [interfaces.md](interfaces.md)
