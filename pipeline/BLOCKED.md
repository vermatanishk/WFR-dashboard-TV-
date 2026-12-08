# Known blockers in this container (2026-12-08 7pm scheduled run)

## This run: 24/31 gates green (7 red) - ClickHouse + Zoho Desk MCP connectors only, REST still down

Both connectors worked (ClickHouse org PlatinumRx, Zoho org 60026539570 via MCP). `pipeline/.zoho.env` is
still absent in this container, so every REST-only script fails immediately. Used the Zoho Desk MCP
fallback (searchTickets by ticketNumber -> internal id -> getTicketComments, full-thread read every time,
paired by ticketNumber not position) for every ticket that needed a fresh Warehouse-comment verdict.

Work done this run:
- Incremental ClickHouse return-request pull for the complaint baseline: 4 chunks (10/17/24 Nov, 1 Dec -
  8 Dec windows) saved to `cmp_returns_*.json`, closing the "returns pull covers through yesterday" gate
  (now 2026-08-26..2026-12-08, no gaps).
- Closed all core + baseline Warehouse-verdict gaps via the MCP fallback: 13 core tickets past T-2 + 9
  provisional re-reads (all confirmed unchanged: denied / no_wh_comment, the usual "We have sent proper
  medicine to CX" denial template or no Warehouse comment at all - one, 272265, read "Not related to our
  inventory" and classified `unrecognized`) + 8 baseline WH-verdict gaps (3 denied, 5 no_wh_comment). **No
  new genuine admissions found this run.**
- `build_eod_auto.py` advanced EOD to T-2 (2026-12-06, 10 tickets, 0 accepted this cycle).
- Re-pulled the last ~10 days of the delivered-orders ClickHouse query (status 70 minus later
  cancel/lost/RTO/test events) to close "delivered-orders counts reach T-2" (now through 2026-12-07).
- Rebuilt in order: `build_full_dataset.py`, `build_report.py`, `build_macro_trend.py`, `build_complaints.py`
  (0 WH verdict gaps), `build_monthly.py`, `cmp_view_spec.py`, `archive_exports.py`, `sanity_check.py --soft`,
  `build_html.py`.
- Gates: **24/31 green** (up from 20/31 at session start today), 7 red - the same 3 structural causes as
  every recent run, unchanged.
- Tests: `test_wh_comment_classifier.py` (99/99), `test_rca.py` (17/17), `test_rca_trend.py`,
  `test_wfr_expiry.py` (0 failures), `check_view_from_export.py` (0/30132 mismatches), `node test_view_js.js
  wfr|damage` (0 diffs), `node test_gsheet_upsert.js` (6/6 pass). `test_complaints.py` (1 failure: unread
  damage photos) and `test_wfr_rca.py` (3 failures: "Inputs pending" rows) are not regressions - same class
  as every recent run. **Not newly chased, same minor findings as last run**: `node test_view_js.js swap`
  (4 cell diffs) and `node test_monthly_js.js` (Dec 1-7 diffs, larger than last run's 1-unit gap since more
  days accumulated) - both traceable to the unpaired swap complaint 5032553 (no return-state yet, needs the
  cdn-blocked image check) and the Google Sheet's formula raw-tab snapshot not being resynced from this
  container (that resync is a `gsheet/Code.gs` trigger on the live Sheet, not a pipeline step here).

Gates still red, same 3 structural causes as every recent run, plus their downstream consequences:

## 1. cdn.platinumrx.in not in this environment's network allowlist (re-confirmed this run: CONNECT tunnel failed, 403)

Blocks every photo-read-dependent gate: 114 damage-tab complaint rows "Photo not read yet" (up from 103,
more complaints entered the 60-day window), most of the "WFR root-cause inputs pending" complaints (199,
up from 179), and the 3 unpaired/unclassified swap cases that need their invoice/label photo read to get a
return-state. An unattended run cannot approve `update_environment` live - needs the owner to add the host
once from an interactive session.

## 2. Zoho Desk REST credentials missing (`pipeline/.zoho.env`)

Still absent. The MCP fallback covered this run's core + baseline WH-verdict backlog fine (22 + 8 tickets),
but does not scale to the full RCA/swap chain's REST-only scripts (`pull_dependency.py`,
`pull_ticket_routing.py`, `pull_swap_tickets.py`, `pull_swap_routing.py`, `read_swap_wh.py`,
`wh_error_log.py`, `recheck_wh_comments.py --extra` for the ~3000-ticket baseline re-read list) - not
attempted this run to stay lean (daily token-budget note), so `swap_export`/`rca_export` stay stuck at
2026-11-28, same as the last several runs.

## 3. RCA item-missing pack-mapping workbook not in this container

`~/Downloads/Pack Quantity & Base Value Changes*.xlsx` still does not exist. Blocks the pack-quantity-
confusion cut of the "Missing/short qty" WFR root-cause complaints.

## Net result (`refresh_all.py gates`): 7 red

- `damage photos read (last 60 days)` - 114 rows, blocked by #1.
- `WFR root-cause inputs complete (60 days)` - 199 complaints, blocked by #1 and #3.
- `order swap export` - through 2026-11-28, blocked by #2.
- `RCA export (root-cause columns)` - through 2026-11-28, blocked by #2.
- `swap residual cases image-checked` - 3 cases (5032553, 4975926, 5044722), blocked by #1.
- `Zoho Desk access` - blocked by #2 (this gate checks REST directly, not the MCP fallback).
- `sanity_check.py` - 5 failing checks, all downstream of #1/#2.

## For the owner

Same asks as every recent run:
1. **Network**: approve the `cdn.platinumrx.in` allowlist prompt once interactively (or add the host in
   environment settings) - fixes every photo-read backlog permanently, which unblocks most of the rest.
2. **Zoho REST**: a persistence mechanism for `pipeline/.zoho.env`, or periodic interactive runs, to let the
   full RCA/swap chain run unattended.
3. The pack-mapping workbook needs to live somewhere this container can read it.

This routine is healthy given what the MCP connectors and ClickHouse alone can reach; the remaining reds
are the same 3 external/structural asks that have recurred for weeks and need a one-time owner action each.
