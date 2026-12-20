---
description: "ADR 0002: ports and adapters, with tests that hold the layer rules."
tags: [adr, docs]
timestamp: 2026-12-06T22:22:04Z
---

# ADR 0002: Ports and adapters, enforced by tests

## Status

Accepted (2026-11-29)

## Context

- **Problem:** parsing rules mixed with files, HTTP, SQL or model calls are hard to test and hard to swap.
- **Testable:** the core must run in tests with fakes and no I/O.
- **Replaceable:** a reader, a model client or a store must change without touching the rules.
- **Independent:** each interface must work without the others.
- **Risk:** a layering rule that only a doc states breaks at the first shortcut.

## Decision

- **Three layers:** we will split the code into domain, application and adapters. Dependencies point inward only.
- **Pure domain:** we will keep the domain layer free of I/O, frameworks and infrastructure packages.
- **Ports:** we will declare each outside dependency as an interface in the application layer. Adapters implement it.
- **One composition root:** we will build the parse service from configuration in a single module. The core never imports it.
- **Separate interfaces:** we will let interfaces share the core and the run store only. They never import each other at load time.
- **Tests enforce it:** we will fail the build on any break of the layer rules. An import test in the normal test run finds it.

## Consequences

- **New dependency:** a library the core needs gets a port and an adapter, not a direct import.
- **Local swaps:** a new model server or store touches one adapter and the composition root.
- **Two exceptions:** the CLI and the container entry point start other interfaces, and only inside a function. Their dependencies stay optional.
- **Cost:** the import test parses every source file on each run.
- **Revisit when:** a second deployable splits out of the package.

## Enforcement

| Rule | Gate | Fails when |
|---|---|---|
| Three layers | `make lint-layers` | The domain imports the application or the adapters, or the application imports the adapters |
| Pure domain | `make lint-layers`, `tests/test_architecture.py::test_core_does_not_import_adapters` | The core imports the composition root, the library entry point or an infrastructure library |
| No I/O in the domain | `tests/test_architecture.py::test_domain_does_no_io` | A domain module calls `open`, `print` or `input`, or reads or writes a file |
| One composition root | `make lint-layers` | A driven adapter imports the composition root or the library entry point |
| Separate interfaces | `make lint-layers`, `tests/test_architecture.py::test_interface_adapters_do_not_import_each_other` | One of api, mcp and worker imports another interface, or the CLI imports one at load time |
| CLI exception only | `tests/test_architecture.py::test_only_cli_may_import_other_interfaces_and_only_lazily` | api, mcp or worker imports another interface, also inside a function |
| Ports | `tests/test_boundary_reads.py::test_the_core_gets_time_only_from_the_clock_port` | The core reads the system time or sleeps without the clock port |
| Narrow ports | `src/application/ports/tests/test_port_rules.py::test_each_port_has_at_most_two_methods`, `src/application/ports/tests/test_port_rules.py::test_each_core_protocol_lives_in_a_ports_module` | A Protocol has more than 2 methods, or a core Protocol is not in `inbound.py`, `outbound.py` or `clock.py` |
| A fake and a contract for each port | `src/application/ports/tests/test_port_rules.py::test_each_port_has_a_fake_with_its_methods`, `src/application/ports/tests/test_port_rules.py::test_each_port_has_a_contract_test` | A port has no fake in `FAKES`, the fake misses a method, or no `test_contract_*.py` names the port in `CONTRACTS` |
| Interfaces use inbound ports | `make lint-layers` | The cli, api, mcp, dashboard, worker, sidecar or sidecar client imports an application package other than `application.ports`. The worker import of `application.pipeline` is the one exception |
| One composition root | `tests/test_boundary_reads.py::test_only_the_entry_points_and_the_composition_root_read_the_environment` | A module that is not an entry point or the composition root reads the environment |
