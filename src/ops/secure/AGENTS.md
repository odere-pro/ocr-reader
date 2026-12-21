---
description: "Secure: the loopback checks, the body and frame size limits and the Unix socket permission check."
tags: [agents, secure]
timestamp: 2026-12-16T12:00:00Z
---

# secure

**Bottom line:** `secure` refuses a URL off the loopback list and a body or a frame over its limit. It refuses a Unix socket with a mode wider than `0660` or a wrong owner or group.

## Why

Documents stay on this computer (rule 2). A socket that other users can open lets them send jobs or read results.

## How

| File | What it holds |
|---|---|
| `checks.py` | `require_local_url`, `check_body`, `check_frame`, `check_socket` and `OsPathStat` |
| `hosts.py` | `is_loopback_host` |
| `config.py` | `SecureConfig`: the host list, the limits, the socket mode, owner and group |
| `codes.py` | The code strings of `secure` |
| `errors.py` | `SecureError` with its code in `code` |
| `ports.py` | `SocketInfo` and `PathStat` |
| `fakes.py` | `FakePathStat` |

- **Hosts:** the host list holds loopback hosts only. A host off the list or off loopback gives `configuration`.
- **Socket:** `check_socket` reads the mode, the owner and the group through `PathStat`. A wider mode, a file that is not a socket or no file gives `configuration`.
- **Contract:** `src/ops/secure/tests/test_socket_contract.py` runs the same checks on `FakePathStat` and on a real socket.
- **Run:** `uv run pytest src/ops/secure`.
- **Open items:** [TODO.md](TODO.md).

### Reuse in another project

1. Put the folder `src/ops/secure/` in `ops/secure/` in the other project. It needs no third-party library.
2. Make the configuration: `SecureConfig.from_mapping({"socket_uid": 1000, "socket_gid": 1000})`.
3. Map the codes of `codes.py` to the codes of the other project.
