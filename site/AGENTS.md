---
description: "Public site: the Astro source of the GitHub Pages site, its rules and how to build it."
tags: [agents, docs]
timestamp: 2026-12-26T12:00:00Z
---

# site

**Bottom line:** the source of the public site: an Astro app that builds plain pages. It tells the idea in seven parts on one page and shows each file of `docs/` as a page. Each fact comes from the code. Git does not hold the build.

## Why

A person can read the idea and the docs without the repo ([ADR 0017](../docs/adr/0017-public-docs-site.md)). The components come from the design system of the owner, as in [dashboard-ui](../dashboard-ui/AGENTS.md).

## How

| File | What it holds |
|---|---|
| `site/export/` | The Python export: `make dev site-data` writes the facts of the code to `site/data/` |
| `site/data/` | The exported facts. Never edit a file here |
| `site/src/content/parts/` | The text of the seven parts |
| `site/src/content/site.json`, `site/src/content/questions.json`, `site/src/content/diagrams.json` | The start cards, the questions with their sources, and the key of each diagram |
| `site/src/lib/data.ts` | `SCHEMAS`: the strict schema of each data file |
| `site/src/lib/parts.ts` | `PARTS`: the order of the parts; `MAX_WORDS`; `widgetOf`: a `{{name}}` line becomes a widget |
| `site/src/lib/content.ts` | The parts, the docs and the commit that the pages read |
| `site/src/lib/docs-nav.ts`, `site/src/lib/links.ts` | The group of each doc; the site address or the GitHub address of each link |
| `site/src/lib/diagram.ts`, `site/src/diagram.css` | The name of each diagram colour, and its colour variable |
| `site/src/lib/search.ts`, `site/src/lib/search-index.ts` | The order of the results; the entries of the index |
| `site/src/lib/dist.ts`, `site/check-dist.mjs` | The check of the built pages: links, anchors, ids, inline code and script size |
| `site/src/scripts/` | The search window, the Escape key of an open row, and the list of parts that follows the scroll |
| `site/src/layouts/Site.astro`, `site/src/components/SideNav.astro` | The one layout of all pages; its left column with the links and the mode button at the bottom |
| `site/e2e/` | The browser tests. Each name starts with the ID of its check, such as LD-7 |
| `.github/workflows/pages.yml` | The tests, the build and the deploy after a push to `main` |

### Change a page

1. For a doc page, edit the file in `docs/`. For a part, edit its file in `site/src/content/parts/`.
2. If you add a doc, add its name to `GROUPS` in `site/src/lib/docs-nav.ts`.
3. If a fact changed in the code, run `make dev site-data`.
4. Run `make dev site` and look at the page.
5. Run `make test site`, then `make dev site-build` and `make test site-e2e`.

### Rules

- **No copied facts:** a part takes a number, a command list or a result from a named line such as `{{tiles}}`, never from typed text.
- **Failures stay visible:** each failed threshold shows in part 1. A new one with no text stops the build.
- **Rows and commands:** a press on a row opens its details. A press on the command in it copies the command.
- **Commands work as they are:** an app command that needs a file has a sample file, or `--help`. A command with a part to replace gets no button that copies it.
- **No other host:** load no script, font, image or data from another server. Write no inline style or script.
- **Works with no script:** a control that needs a script has the class `needs-script`. Its content shows without it.
- **Exact versions:** pin each package with no `^` or `~`. Commit the lock file. Never run install scripts.
- **Pinned actions:** name each action by its full commit SHA.
- **Kit first:** use the `astro-kit` skills for a component and the `design-principles` skills for a screen. Add a row to [TODO.md](TODO.md) for each local rule that the kit must hold.
