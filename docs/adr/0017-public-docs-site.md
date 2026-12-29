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
- **Seven parts on one page:** we will tell the idea in seven parts on the start page. A reader can scroll through all of them. Each doc has its own page, and all pages share one layout.
- **Facts from the code:** we will export each number, command, option, endpoint, limit and error code from the code to data files. A page holds no such fact of its own.
- **Real answers:** we will send each documented API call during the export and keep its answer.
- **Failures shown:** we will show each failed threshold beside the good results.
- **Strict data:** we will stop the build when a data file is missing, has an unknown key or has a wrong type.
- **No broken links:** we will stop the build when a link, an anchor or a diagram is missing.
- **No other host:** we will load scripts, fonts, pictures and data from the site only.
- **Search on the site:** we will build one index from the same data as the pages. With no script, the page links to the list of docs.
- **One drawing for both modes:** we will draw each diagram inline with the colour variables of the design system.
- **Browser checks:** we will test the built pages in a browser: accessibility, widths, keys, search, clipboard and print.
- **Deploy job only:** we will let the server test, build and deploy the site after a change on the main branch. The gate of the repo stays on the machine of the owner.
- **Few rights:** we will give the right to publish to the deploy job only, and pin each action to one commit.

## Consequences

- **Easy:** a change of a doc is live after the merge, with no second edit.
- **Limit:** a new doc needs a place in the menu, or the build stops.
- **Limit:** a new colour or a new box in a diagram needs a name or a key row, or the tests fail.
- **Limit:** a change of a command, an option or an eval result needs a new export, or `make check` fails.
- **Limit:** everything in the docs folder is public on the site.
- **Cost:** one more set of packages to keep patched, with a browser for the tests.
- **Revisit when:** the docs need versions.

## Enforcement

| Rule | Gate | Fails when |
|---|---|---|
| Facts from the code | `make check` | A stored data file differs from what the code gives |
| Real answers | `make check` | A documented call gives another answer than the stored one |
| Strict data | `make test site` | A data file is missing or does not fit its schema |
| Failures shown | `make test site` | A failed threshold has no text |
| One drawing for both modes | `make test site` | A colour has no name, or a box has no key row |
| No broken links | `make dev site-build` | A built page or the search index has an address with no target |
| No other host | `make dev site-build` | A built page holds an inline style or an inline script |
| Browser checks | `make test site-e2e` | A page breaks a rule of accessibility, width, keys, search, clipboard or print |
