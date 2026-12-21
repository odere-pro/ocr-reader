---
description: "ADR 0014: declared layer contracts, boundary reads, closed error codes, narrow ports and domain groups."
tags: [adr, docs]
timestamp: 2026-12-16T01:01:33Z
---

# ADR 0014: Foundations and domain groups

## Status

Proposed (2026-12-16)

## Context

- **Late fixes:** a reference project added a clock port, closed error codes, narrow ports, declared import contracts and gated docs late, after many fix commits. We add them first.
- **Hand-written rules:** a test that parses the source holds the layer rules today. A declared contract is shorter and gives a clear message when it breaks.
- **Hidden reads:** the core read the system time directly, and many modules read the environment. A test was not able to set the time.
- **Open codes:** each error spec held its exit code and its HTTP status. These are transport facts in the domain.
- **Wide ports:** some ports have up to six methods, and their fakes sit far from them.
- **Flat domain:** the domain has 11 flat features with an import order that no folder shows. Other code imports inner modules, so the package names are not the real public names.

## Decision

- **Declared contracts:** we will declare the layer, core and interface rules as import contracts and run them in the check target. The parse tests stay only for the rules that a contract cannot see.
- **Boundary reads:** we will let the core read time only through a clock port. Only the entry points and the composition root read the environment.
- **Closed codes:** we will keep each error code in one closed enum with one fault group. Each entry point maps each code once to its exit code or HTTP status.
- **Narrow ports:** we will split each port to two methods or fewer and put its fake next to it. Each real adapter gets a contract test that also runs on the fake.
- **Surfaces use ports:** we will let the interfaces import only the ports of the application. The worker keeps one named exception.
- **Domain groups:** we will put the domain features in four ranked groups: kernel, tables, statement and checks. A group imports only lower ranks.
- **Public names:** we will let a feature import another feature only through its package and its public names.
- **Gated docs:** we will name the code and the gate of each pattern in one patterns guide. Each ADR with a gate gets an Enforcement table, and a test checks each name.

## Consequences

- **Rename cost:** a rename of a pattern symbol or a gate test also changes the patterns guide or an ADR. The test finds each broken name.
- **New tool:** the development tools get an import linter. The check target runs it.
- **Same output:** reports, CSV files, error code strings, exit codes, HTTP statuses and audit lines do not change.
- **Many moved lines:** the domain groups move 11 features and rewrite their import lines in one step.
- **Revisit when:** the import linter cannot express a rule that the groups or the surfaces need.

## Enforcement

| Rule | Gate | Fails when |
|---|---|---|
| Declared contracts | `make lint layers` | An import breaks the layer, core or interface contracts |
| Boundary reads | `tests/test_boundary_reads.py::test_the_core_gets_time_only_from_the_clock_port`, `tests/test_boundary_reads.py::test_only_the_entry_points_and_the_composition_root_read_the_environment` | The core reads the time directly, or another module reads the environment |
| Closed codes | `src/domain/kernel/errors/tests/test_codes.py::test_each_code_is_in_exactly_one_fault_group`, `src/domain/kernel/errors/tests/test_codes.py::test_no_code_string_sits_outside_the_errors_feature`, `src/adapters/cli/tests/test_exits.py::test_each_code_has_one_exit_code_row`, `src/adapters/api/tests/test_status.py::test_each_code_has_one_http_status_row` | A code has no group, two groups or no row, or a code string sits outside the errors feature |
| Narrow ports | `src/application/ports/tests/test_port_rules.py::test_each_port_has_at_most_two_methods`, `src/application/ports/tests/test_port_rules.py::test_each_port_has_a_contract_test` | A port has more than two methods, no fake or no contract test |
| Surfaces use ports | `make lint layers` | An interface imports the application outside its ports |
| Domain groups | `make lint layers` | A group imports a higher rank |
| Public names | `tests/test_public_names.py::test_code_outside_a_domain_feature_imports_only_its_public_names` | Code outside a domain feature imports its inner module or a name that is not in its `__all__` |
| Gated docs | `tests/test_patterns_doc.py::test_each_code_reference_of_the_patterns_doc_exists`, `tests/test_patterns_doc.py::test_each_gate_of_an_adr_enforcement_table_exists` | A pattern or a gate names a path, a symbol, a link or a target that does not exist |
