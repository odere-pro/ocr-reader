---
description: "ADR 0007: each quality limit is a test."
tags: [adr, docs]
timestamp: 2026-12-06T22:22:04Z
---

# ADR 0007: Quality limits as tests

## Status

Accepted (2026-11-29)

## Context

- **Problem:** a quality rule that no command checks is a wish.
- **Small:** a reader must hold one module in their head.
- **Simple:** a reviewer must follow any function.
- **Covered:** the rules and use cases must stay tested.
- **Edges:** code that meets files, networks and models must stay tested too, but a blended total hides a gap.

## Decision

- **Enforced limits:** we will enforce module size, function complexity and static types. We will also enforce a lint rule set and the test coverage of the core and the adapters.
- **Fail the build:** we will run each limit in the standard quality gate and fail it on a breach.
- **Two coverage gates:** we will give the core and the edges their own minimum, read from one test run.
- **Size in tests:** we will check module size in a plain unit test. The test names the module and its line count.
- **One value each:** we will keep one value per limit, in the configuration or in the test. Docs quote it and never redefine it.
- **Listed exceptions:** we will name the rule in each lint exception, per file or per line.
- **Split, never raise:** we will split a module at the limit and never raise the limit to fit a feature.

## Consequences

- **Gap:** only module size runs in a plain test run. Coverage, complexity and types need the full gate. A plain coverage run reports and does not gate.
- **Cost:** a module near the limit forces a split before a feature lands.
- **Safe splits:** characterization tests pin behaviour before and after a split.
- **Revisit when:** a limit blocks a change that reviewers agree is clearer as one unit.
