---
description: "ADR 0015: a core image without a route out and a sidecar image that holds the operations modules and the only model route."
tags: [adr, docs]
timestamp: 2026-12-20T19:26:55Z
---

# ADR 0015: Sidecar image for operations

## Status

Proposed (2026-12-20). Amends [ADR 0004](0004-local-only-security.md) and [ADR 0010](0010-out-of-process-reader.md).

## Context

- **One image for all:** the server image holds the parse code and the servers. A model route in the same image puts the route out next to the document code.
- **Operations modules:** `src/ops/` holds the model door, the events, the checks and the frames. They import no app package, so a second process can run them.
- **Production shape:** a production app runs its model calls and its run store in a separate process with its own limits.

## Decision

- **Two images:** we will build the targets `core` and `sidecar` from one `Dockerfile` and one distroless `runtime` stage. Both run as a non-root user with a read-only root.
- **Core:** the core image holds the parse code, `cli`, `api`, `mcp`, `worker` and `dashboard`. It holds no model client and no `ops/gateway`. Its services use internal networks only.
- **Sidecar:** the sidecar image holds `ops/*`, the model clients, the telemetry store and `docs/compliance/models.yaml`. It is the only service with a route out, to the model host on the host loopback through the host gateway.
- **Socket:** the two talk over a Unix socket in a shared volume, mode `0660`, group `ocrsock` (gid 10001). The sidecar serves and never dials the core. The sidecar has no HTTP port.
- **Start order:** the core waits for a healthy sidecar. The health check sends a `ping` frame on the socket.
- **Failure:** one try and one time limit, then a stable `error_code`. No retry and no fallback.
- **Remote route:** the router key goes only to the service `sidecar-eval` of the `eval` profile.
- **Inspector:** the MCP Inspector moves to the `dev` profile.

## Consequences

- **ADR 0004:** the loopback rule now holds in the sidecar. The core has no model route at all.
- **ADR 0010:** "servers without a route out" holds for the core. The sidecar keeps the one route out.
- **Cost:** one more image to build and scan, and one more service that must be healthy before the core starts.
- **Cost:** until the sidecar entry point exists, the stack does not start, because its health check fails.
- **Revisit when:** a second model host or a remote production route is needed.

## Enforcement

| Rule | Gate | Fails when |
|---|---|---|
| Two images | `tests/test_image_shape.py::test_core_and_sidecar_come_from_one_distroless_runtime` | A target is missing, or it does not come from the distroless runtime |
| Core | `tests/test_image_shape.py::test_the_core_holds_no_model_route_and_the_sidecar_no_surface`, `tests/test_image_shape.py::test_a_core_service_has_no_route_out` | The core keeps a model client, or a core service joins a network with a route out |
| Sidecar | `tests/test_image_shape.py::test_the_sidecar_is_the_route_out_to_the_host_model`, `tests/test_image_shape.py::test_the_sidecar_image_holds_the_digest_record_and_pings_its_socket` | The sidecar has no route to the host model, or no digest record |
| Socket | `tests/test_image_shape.py::test_the_socket_volume_is_for_the_sidecar_user_and_the_shared_group` | The socket volume has another mode, owner or group |
| Start order | `tests/test_image_shape.py::test_a_socket_client_waits_for_a_healthy_sidecar_and_shares_its_group`, `tests/test_image_shape.py::test_the_sidecar_has_no_port_and_a_ping_health_check` | A client starts before a healthy sidecar, or the sidecar opens a port |
| Remote route | `tests/test_image_shape.py::test_the_router_key_reaches_only_the_eval_profile` | A service outside the `eval` profile gets the router key |
| Inspector | `tests/test_image_shape.py::test_the_inspector_is_a_dev_profile_service` | The Inspector starts outside the `dev` profile |
| Closed services | `tests/test_image_shape.py::test_every_service_is_closed_and_limited`, `make image-test` | A service is writable, keeps a capability or has no limit |
