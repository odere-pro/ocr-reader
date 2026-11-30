# ADR 0011: Per-account results in one report

## Status

Accepted (2026-11-30)

## Context

- **Bank files hold several accounts:** one export can carry many accounts or currencies. One merged result has no true balance.
- **Wrong account is silent:** a row booked on the wrong account can pass every sum.
- **Permanent ids:** a host app stores ids that are made from the row's account.
- **Private numbers:** quality facts are stored and shown where account numbers must not be.
- **Same statement, two files:** a statement can come alone or among others, and its ids must not differ.

## Decision

- **Split only on proof:** we will split a file only when every statement with rows names its account. It must name no more than one currency.
- **Doubt stays visible:** we will keep any other file as one result that fails a gate.
- **One flat list:** we will keep all rows in one list, and each row points to its account.
- **Empty over wrong:** we will leave the fields of the whole file empty where they would be true of one account only.
- **Own gates:** we will judge every gate per account, and a file passes when each account does.
- **Place, not number:** we will name an account in a quality fact by its place in the file. The quality of one account holds no text of the document.
- **Own ids:** we will make the ids of a row from its own account and currency, as its statement prints them. They are unique inside one split result.
- **No empty account:** we will list no account without rows, and never drop what such a statement reports.
- **One source of the account:** we will take the account of a file of one account from its statement, never from other text. A file that is not split names none.
- **Bank from own codes:** we will name the bank from the codes of the accounts, or the exact name its maker signs with. Every statement must point at one bank. Any other text of such a file never counts.

## Consequences

- **Usable files:** a file with several accounts can be verified without a person.
- **Partial trust:** a host app can take the verified accounts of a file and hold back the rest.
- **Cost:** a breaking schema version, and readers must follow the pointer.
- **Cost:** the ids of bank files change once, because their account is known now.
- **Limit:** pages that name no account, such as sheets, are never split.
- **Limit:** rows of a file that is not split have ids without an account.
- **Limit:** equal rows in two statements of one account are counted on, so the later one differs from its own file.
- **Limit:** the details of the whole file's gates may quote a bad line, as they did before.
- **Limit:** a file of two banks has no bank.
- **Revisit when:** a file needs a bank per account.
