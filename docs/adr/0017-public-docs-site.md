---
description: "ADR 0017: the public site is static, reads the docs of the repo and shows the failed results."
tags: [adr, docs]
timestamp: 2026-12-26T12:00:00Z
---

# ADR 0017: Public docs site

## Status

Accepted (2026-12-26)

## Context

- **Hard to read:** the idea and the docs are in many files. A person must know the repo to find them.
- **Two readers:** the docs serve agents and people. A second set of docs for people becomes old.
- **Trust:** a page that shows only good results gives a wrong picture of the app.
- **No server checks so far:** each check runs on the machine of the owner.

## Decision

- **Built pages:** we will publish pages that are built before the deploy. Each page reads fully without a script.
- **One source:** we will build the doc pages from the docs in the repo. The site holds only the short text that explains the idea.
- **Live results:** we will read each result number from the stored eval results at build time. No page text holds one.
- **Failures shown:** we will show each failed threshold beside the good results.
- **No broken links:** we will stop the build when a link, an anchor or a diagram is missing.
- **No other host:** we will load scripts, fonts, pictures and data from the site only.
- **Search on the site:** we will build one index of the docs with the pages. A script of the site reads it. With no script, the page links to the list of docs.
- **Diagrams in two modes:** we will build the light picture of each diagram from its dark file with one colour table.
- **Deploy job only:** we will let the server build and deploy the site after a change on the main branch. The gate of the repo stays on the machine of the owner.
- **Few rights:** we will give the right to publish to the deploy job only, and pin each action to one commit.

## Consequences

- **Easy:** a change of a doc is live after the merge, with no second edit.
- **Limit:** a new doc needs a place in the menu, or the build stops.
- **Limit:** everything in the docs folder is public on the site.
- **Cost:** one more set of packages to keep patched.
- **Limit:** a new colour in a diagram needs a light colour, or the build stops.
- **Revisit when:** the docs need versions.

## Enforcement

| Rule | Gate | Fails when |
|---|---|---|
| Live results | `make test site` | A metric is missing from the eval results |
| Failures shown | `make test site` | A failed threshold has no text |
| No broken links | `make dev site-build` | A built page has a link or an anchor with no target |
| No other host | `make dev site-build` | A built page holds an inline style or an inline script |
| Search on the site | `make dev site-build` | An address in the search index has no page or no anchor |
| Diagrams in two modes | `make test site` | A colour of a diagram has no light colour |
