---
description: "ADR 0016: the dashboard is a small local app that runs its own script from its own server only."
tags: [adr, docs]
timestamp: 2026-12-26T01:10:00Z
---

# ADR 0016: Dashboard as a local app

## Status

Accepted (2026-12-26). Builds on [ADR 0012](0012-dashboard-actions-and-inspector.md).

## Context

- **Own look:** the dashboard had its own markup and its own CSS in the server code. The owner has a design system with tested parts.
- **No script so far:** the browser refused every script on the page. A page of the design system needs one.
- **Untrusted text:** the pages show file names, bank names and error texts that come from documents.
- **Offline:** the app runs with no network, and a user of the app has no Node.

## Decision

- **Small app:** we will build the pages as a small browser app. The server keeps the data, the guards and the actions, and gives data only.
- **Own script only:** we will let the browser load scripts, CSS, fonts and data from the dashboard server only. No page holds an inline script or an inline style.
- **Design system:** we will take the parts, the colours and the spacing from the design system of the owner. We write local markup only where no part fits.
- **Build files in the repo:** we will commit the built files. To run or to package the app needs no Node.
- **Fresh build:** we will store a hash of the source and of each built file. A check fails when the build is older than its source.
- **Known files only:** we will serve only the built files that the build lists.
- **Escaped text:** we will let the framework escape all text from data. Only the icons of the design system go in as markup.
- **Same guards:** we will keep the guards of [ADR 0012](0012-dashboard-actions-and-inspector.md): the host, the origin, the page secret, the named actions and the fixed targets.
- **Secret in the data:** we will send the page secret with the data of the pages that have actions. The server gives no other origin the right to read it.
- **Pinned packages:** we will pin each package to an exact version with its hash. Install scripts never run.

## Consequences

- **Easy:** a page changes in one small component, and it looks like the other apps of the owner.
- **Easy:** scripts can read the data of each page.
- **Limit:** page text now depends on the framework to escape it. A fault there can run a script with the rights of the page.
- **Limit:** a browser without scripts shows no data.
- **Cost:** a third set of packages to keep patched, after the Python packages and the test page.
- **Cost:** a developer needs Node to change a page, and commits the source and the build together.
- **Revisit when:** the design system stops, or the dashboard must be open to a second user.

## Enforcement

| Rule | Gate | Fails when |
|---|---|---|
| Own script only | `src/adapters/dashboard/tests/test_dashboard_actions.py::test_every_page_has_the_security_headers` | The policy allows an inline script, an inline style or another host |
| Fresh build | `src/adapters/dashboard/tests/test_dashboard_static.py::test_the_committed_dashboard_build_is_fresh` | The source or a built file differs from the stored hash |
| Known files only | `src/adapters/dashboard/tests/test_dashboard_static.py::test_a_name_that_is_not_in_the_build_is_not_found` | The server gives a file that the build does not list |
| Escaped text | `make test ui` | A page puts text from data in as markup, or holds an inline style |
| Same guards | `src/adapters/dashboard/tests/test_dashboard_actions.py::test_a_post_of_another_page_is_refused`, `src/adapters/dashboard/tests/test_dashboard_actions.py::test_a_post_without_the_token_of_the_page_is_refused`, `src/adapters/dashboard/tests/test_dashboard_actions.py::test_a_post_to_another_host_name_is_refused` | An action runs for another origin, without the page secret or for another host |
| Secret in the data | `src/adapters/dashboard/tests/test_dashboard_actions.py::test_every_page_has_the_security_headers` | A reply gives another origin the right to read it |
