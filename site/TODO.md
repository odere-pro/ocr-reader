---
description: "Open items of the public site: what the kit must hold and what a reader still misses."
tags: [todo, docs]
timestamp: 2026-12-26T12:00:00Z
---

# TODO: site

**Bottom line:** 9 open items. Remove an item when it is done.

| Item | Why it is open | Who decides |
|---|---|---|
| Close a row note with Escape on the row | The kit closes it only with the focus in the note. `site/src/scripts/row-escape.ts` adds the key | Owner of the kit |
| Show the state of a side column in its icon | The kit fills the full button of an open column. The owner wants only the small part of the icon filled. `site/src/site.css` sets it | Owner of the kit |
| Give the `ModeSwitch` an icon form | The kit has only a text button and no moon or sun icon. `site/src/components/ModeButton.astro` draws them | Owner of the kit |
| Give the left column a place for its foot | The kit puts all content at the top. `site/src/site.css` holds the foot at the bottom | Owner of the kit |
| Keep the current part in view on a phone | The `PartNav` does not scroll to it. `site/src/scripts/side-list.ts` does | Owner of the kit |
| Give the kit a solid top bar for a phone | The kit bar is glass, and the owner asked for a solid one. `site/src/site.css` sets it | Owner of the kit |
| Give the kit a top bar with 2 rows for a phone | The name, the search, the mode and the current page do not fit in 1 row | Owner of the kit |
| Show the full text of a cut item in the list of docs | The `AppNav` sets no `title`, so a pointer does not show the full name of a long doc | Owner of the kit |
| Take pictures of each part as a test | The browser tests find no fault of the look. A picture test needs 1 Linux image | Owner of the repo |
