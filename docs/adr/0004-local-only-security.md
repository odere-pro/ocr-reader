---
description: "ADR 0004: the local-only security model."
tags: [adr, docs]
timestamp: 2026-12-06T22:22:04Z
---

# ADR 0004: Local-only security model

## Status

Accepted (2026-11-29)

Amended by [ADR 0015](0015-sidecar-image-for-operations.md): in the containers, only the sidecar image holds a model route.

## Context

- **Asset:** bank statements are personal financial data.
- **Threat:** data leaves over the network, through a proxy, or through a tunnel that looks local.
- **Threat:** a crafted file exhausts memory or disk.
- **Scope:** one user on one machine. There is no multi-user server.

## Decision

- **Loopback only:** we will accept only loopback hosts for the model server, and no setting widens that. We bind every interface to loopback on the host.
- **Evaluation exception:** we will open one remote route only for the evaluation profile of the sidecar ([ADR 0015](0015-sidecar-image-for-operations.md)). It takes only synthetic inputs from a fixed list. The sidecar hashes the sent bytes and refuses each input off the list.
- **Check the process:** we will accept only a known local model server on the model port. We check it again before a call once a fixed time has passed.
- **No model elsewhere:** we will refuse a model that a local server runs on another machine.
- **No proxies, no redirects:** we will skip proxy settings and follow no redirects in the HTTP client.
- **Network guard:** we will block every non-loopback DNS lookup and connection in CLI commands.
- **No API auth:** we will give the REST API and MCP server no login. The app refuses a non-loopback bind and tells the user to add a gateway.
- **Bounded input:** we will limit bytes, archive entries and ratio, pixels, pages and rows of every input.
- **Real type:** we will take the file type from the bytes, not the name.
- **Safe parsing:** we will parse XML with entity expansion off, and never run spreadsheet formulas or macros.

## Consequences

- **Minimal retention:** by default, we keep an uploaded file only when its run needs a person to look at it. The user can keep more or none.
- **Gap:** the network guard is on for the CLI and for servers started from the environment. It is off for an embedded app unless its configuration turns it on.
- **Gap:** the process check needs a port-owner tool. Without it, the check passes.
- **Remote use:** needs a gateway the user runs. The app never adds auth itself.
- **Revisit when:** the app must serve more than one user or machine.

## Enforcement

| Rule | Gate | Fails when |
|---|---|---|
| Loopback only | `src/adapters/models/tests/test_models.py::test_a_listed_host_that_is_not_loopback_is_refused`, `tests/test_servers.py::test_servers_bind_loopback_only` | A model host or a server bind is not loopback |
| Evaluation route | `src/adapters/sidecar/tests/test_eval_route.py::test_the_app_profile_refuses_the_eval_route`, `src/adapters/sidecar/tests/test_eval_route.py::test_a_file_off_the_allow_list_is_refused_with_no_outbound_call` | The app profile or a file off the synthetic allow-list reaches the `use: eval` route |
| Check the process | `tests/test_security.py::test_ssh_tunnel_on_model_port_is_refused` | A tunnel on the model port passes the check |
| No model elsewhere | `src/domain/kernel/errors/tests/test_local_model.py::test_a_model_the_server_runs_elsewhere_gets_no_document` | A model that runs on another machine gets a document |
| No redirects | `src/adapters/models/tests/test_models.py::test_redirect_not_followed` | The HTTP client follows a redirect |
| Network guard | `tests/test_security.py::test_guard_blocks_dns_and_connect` | A CLI command opens a non-loopback lookup or connection |
| Bounded input | `src/adapters/readers/tests/test_readers.py::test_sniff_zip_entry_count_and_ratio_caps` | An archive over the entry or ratio cap is read |
| Real type | `src/adapters/readers/tests/test_readers.py::test_sniff_routes_bank_formats_by_content_not_extension` | The file name, not the bytes, sets the type |
| Safe parsing | `tests/test_security.py::test_build_service_defuses_stdlib_xml` | The XML parser expands entities |
