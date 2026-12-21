---
description: "Gateway: the one model door, with route checks, one concurrency gate, one time limit and token and cost counts."
tags: [agents, gateway]
timestamp: 2026-12-16T12:00:00Z
---

# gateway

**Bottom line:** `Gateway.call` checks the route, then runs one call through `ModelClient` inside one concurrency gate and one time limit. It counts the tokens and the cost of each answer.

## Why

All model calls go through one door (rule 2 and rule 4). The evaluation route is for synthetic files only, so a real file never leaves this computer.

## How

| File | What it holds |
|---|---|
| `door.py` | `Gateway`: the route check, the key check, the gate and the time limit |
| `usage.py` | `Usage` and `UsageCounter`: calls, tokens and cost |
| `hosts.py` | `is_loopback_host`: the same check as in `secure` |
| `config.py` | `GatewayConfig` and `RouteConfig` |
| `codes.py` | The code strings of `gateway` |
| `errors.py` | `GatewayError` with its code in `code` |
| `ports.py` | `ModelCall`, `Completion`, `ModelClient` and `Clock` |
| `fakes.py` | `FakeModelClient` and `FakeClock` |

- **App route:** the host must be loopback and on `allowed_hosts`, else `model_route_refused` before a call.
- **Evaluation route:** it opens only on the `eval` profile, for an `https` host on `eval_hosts` and an input SHA-256 on `eval_digests`. Else `model_route_refused` before a call.
- **Key:** a route that names `key_env` needs that key in `keys`. Else `model_key_missing`, and `missing_keys` lists the route. The sidecar calls `missing_keys` at start on the `eval` profile. There is no default key.
- **Gate and time limit:** the gate is an instance. A slot stays held until the call ends. One call gets `time_limit_s`, then `timeout`. There is no second try.
- **Client:** the host gives the `ModelClient`. The sidecar gives `PortModelClient` (`src/adapters/sidecar/handlers.py`), which runs the `adapters.models` provider call and gives its token counts. `src/ops/gateway/tests/test_client_contract.py` holds the checks of `FakeModelClient`.
- **Run:** `uv run pytest src/ops/gateway`.
- **Open items:** [TODO.md](TODO.md).

### Reuse in another project

1. Put the folder `src/ops/gateway/` in `ops/gateway/`, and write a `ModelClient` for the model server.
2. Make the configuration: `GatewayConfig.from_mapping({"routes": {"local": {"base_url": "http://127.0.0.1:11434"}}})`.
3. Read the keys from the environment in the entry point, and give them to `Gateway(config, client, keys=...)`.
4. Map the codes of `codes.py` to the codes of the other project.
