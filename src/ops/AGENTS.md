---
description: "Operations modules: the root of four standalone modules that import no app package and no other module of this root."
tags: [agents, src]
timestamp: 2026-12-16T12:00:00Z
---

# ops

**Bottom line:** each folder here is one standalone operations module. A module imports only the standard library and its own third-party library. It imports no app package and no other module of this root.

## Why

Operational logic in one place can move to a sidecar process, and a different project can use one module folder. The model door, the frame protocol, the local checks and the events must not depend on the parse code.

## How

| Module | What it does | Third-party library |
|---|---|---|
| `frames/` | The versioned frame protocol with fixed byte vectors | none |
| `secure/` | Loopback checks, body and frame limits, socket permission checks | none |
| `gateway/` | The one model door: route checks, one concurrency gate, one time limit, token and cost counts | none |
| `observe/` | Events with codes, IDs, counts and times only, and metrics from events | none |

- **Own parts:** each module has `config.py` with `from_mapping`, `codes.py`, `ports.py` with narrow `Protocol` types, `fakes.py` with one fake for each port, and `tests/`.
- **No environment, no file:** a module reads no environment variable and no file. The entry point reads them and gives a mapping to `from_mapping`.
- **Codes:** each code string in a `codes.py` is a member of `domain.kernel.errors.Code`. A module error carries its code in `code`.
- **One try:** a module never tries a call again. One call has one time limit, then it gives a stable code. No module has a retry, a backoff, a circuit breaker or a fallback.
- **Callers:** only `adapters/sidecar` and `adapters/sidecar_client` use these modules. The core imports none of them, and `make lint-layers` holds that.
- **Gates:** `make lint-layers` holds the import contracts of `ops`. `tests/test_ops_rules.py` checks the imports, the own parts, the codes and the port size. It also checks that no module tries again or reads the environment or a file.
- **Run:** `uv run pytest src/ops`: runs the tests of all modules.
