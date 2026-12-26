---
description: "Dashboard UI: the Svelte source of the dashboard pages, its rules and how to build it."
tags: [agents, dashboard]
timestamp: 2026-12-26T01:10:00Z
---

# dashboard-ui

**Bottom line:** the source of the dashboard pages: a Svelte app built with Vite. The build goes to `src/adapters/dashboard/static/`, and Git holds both.

## Why

The dashboard runs its own script from its own server only, and it takes its parts from the design system `@odere-pro/ui-components-kit-svelte` ([ADR 0016](../docs/adr/0016-dashboard-as-a-local-app.md)). The Python side is in [src/adapters/dashboard](../src/adapters/dashboard/AGENTS.md).

## How

| File | What it holds |
|---|---|
| `dashboard-ui/src/main.ts`, `dashboard-ui/src/App.svelte` | The start of the app; the frame, the navigation, the mode switch and the load of the page data |
| `dashboard-ui/src/routes.ts` | The page of each address, its title, its `/api/<page>` address and `REFRESH_MS` |
| `dashboard-ui/src/data.ts` | `load`: one request, and one clear message when it fails |
| `dashboard-ui/src/types.ts` | The contract: the JSON shape of each `/api/<page>` reply |
| `dashboard-ui/src/pages/` | One component for each page |
| `dashboard-ui/src/app.css` | The space between blocks, the rows and the columns of all pages |
| `dashboard-ui/src/parts/` | Parts that several pages share, such as `TableView.svelte` and `Listing.svelte` |
| `*.test.ts` in `dashboard-ui/src/` | The Vitest tests. They are not part of the source hash |
| `dashboard-ui/manifest.mjs` | Copies the licences and writes `manifest.json` with the hash of the source and of each built file |
| `dashboard-ui/package.json`, `dashboard-ui/package-lock.json` | The packages, each at an exact version with its hash |

### Change a page

1. Edit the page in `dashboard-ui/src/pages/` or the part in `dashboard-ui/src/parts/`.
2. If the JSON changes, change `dashboard-ui/src/types.ts` and the builder in `src/adapters/dashboard/` in the same commit.
3. Run `make test ui`. It checks the types and runs the tests.
4. Run `make dev ui`. It installs the packages and builds the app.
5. Commit the source and the build together. `make check` fails when the build is older than the source.

### Rules

- **No inline style:** use a `<style>` block with the `--ui-*` tokens. The policy of the server refuses a `style` attribute.
- **No `{@html}`:** only an icon of the kit goes in as HTML. `dashboard-ui/src/shell.test.ts` checks both rules.
- **No other host:** load no script, font, image or data from another server.
- **Exact versions:** pin each package in `package.json` with no `^` or `~`. Commit the lock file. Never run install scripts.
- **Links and forms:** each link loads its page. A filter is a `GET` form and an action is a `POST` form with the token of the page.
- **Refresh:** `poll` of a route in `routes.ts` says if its page asks again after `REFRESH_MS`. Progress always asks again. A run asks while it is in progress, and the MCP Inspector while it starts or stops. `dashboard-ui/src/shell.test.ts` tests this.
- **Kit first:** use a kit component. If none fits, write local markup with kit tokens and add a row to [TODO.md](TODO.md).
- **Open items:** [TODO.md](TODO.md).
