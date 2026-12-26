---
description: "Open items of the dashboard UI: what the design system does not do yet."
tags: [todo, dashboard]
timestamp: 2026-12-26T01:10:00Z
---

# TODO: dashboard-ui

**Bottom line:** 4 open items. Remove an item when it is done.

| Item | Why it is open | Who decides |
|---|---|---|
| Use the kit `DataTable` for all tables | Its cells hold text only, and a run id must be a link. `TableView.svelte` fills a kit `Table` instead | Owner of the kit |
| Submit a form with the kit `Button` | The part never submits, so `PostButton.svelte` calls `requestSubmit()` | Owner of the kit |
| Show the days by result in one chart | The kit has no stacked bars. The split is a table on Metrics | Owner of the kit |
| Show 14 days in the daily chart | 14 labels of the kit `BarChart` do not fit at 390 px, so the chart shows 7 | Owner of the kit |
