---
description: "Public site: the Astro source of the GitHub Pages site, its rules and how to build it."
tags: [agents, docs]
timestamp: 2026-12-26T12:00:00Z
---

# site

**Bottom line:** the source of the public site: an Astro app that builds plain pages. It tells the idea in seven parts and shows each file of `docs/` as a page. Git does not hold the build.

## Why

A person can read the idea and the docs without the repo ([ADR 0017](../docs/adr/0017-public-docs-site.md)). The parts come from the design system of the owner, as in [dashboard-ui](../dashboard-ui/AGENTS.md).

## How

| File | What it holds |
|---|---|
| `site/src/content/parts/` | The text of the seven parts of the home page |
| `site/src/content.config.ts` | The two collections, `docs` and `parts`, with their front matter schema |
| `site/src/lib/parts.ts` | `PARTS`: the order of the parts; `widgetOf`: a `{{name}}` line becomes a widget |
| `site/src/lib/docs-nav.ts` | `GROUPS`: the group of each doc |
| `site/src/lib/links.ts` | The site address or the GitHub address of each link |
| `site/src/lib/results.ts` | The tiles and the failed thresholds, read from `eval/RESULTS.md` |
| `site/src/lib/diagram.ts` | The size of each diagram; `LIGHT`: the light colour of each dark colour |
| `site/src/lib/search-index.ts`, `site/src/pages/search.json.ts` | `entriesOf`: the index entries of one doc; the index file of the built site |
| `site/src/lib/search.ts`, `site/src/components/Search.astro` | `find`: the results for a text; the search window in the header |
| `site/src/lib/dist.ts`, `site/check-dist.mjs` | The check of the built pages: links, anchors, ids, inline code and the search index |
| `site/src/components/`, `site/src/layouts/`, `site/src/pages/` | The drawing of the pages with kit components |
| `site/src/site.css` | The few local styles |
| `.github/workflows/pages.yml` | The build and the deploy after a push to `main` |

### Change a page

1. For a doc page, edit the file in `docs/`. For a part, edit its file in `site/src/content/parts/`.
2. If you add a doc, add its name to `GROUPS` in `site/src/lib/docs-nav.ts`.
3. Run `make dev site` and look at the page.
4. Run `make test site`, then `make dev site-build`.

### Rules

- **No copied numbers:** a part takes a result from a named line such as `{{tiles}}`, never from typed text.
- **Failures stay visible:** each failed threshold shows on the home page. A new one with no text stops the build.
- **No other host:** load no script, font, image or data from another server. Write no inline style or script.
- **Two modes for a diagram:** a new colour in a diagram needs a light colour in `LIGHT`, or the build stops.
- **Search with no script:** the search button shows only after the script starts. Before that, a link to the list of docs shows.
- **Exact versions:** pin each package with no `^` or `~`. Commit the lock file. Never run install scripts.
- **Pinned actions:** name each action by its full commit SHA.
- **Kit skills:** use the `astro-kit` skills for a component and the `design-principles` skills for a screen. `.claude/settings.json` enables both plugins.
- **Open items:** [TODO.md](TODO.md).
