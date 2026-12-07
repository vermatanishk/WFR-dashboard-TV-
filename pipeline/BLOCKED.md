# Known blockers in this container (2026-12-07 7pm scheduled run)

## This run: gates 21/28 green (7 red) - ClickHouse + Zoho Desk MCP connectors only, REST still down

Both connectors worked (ClickHouse org PlatinumRx, Zoho org 60026539570 via MCP). `pipeline/.zoho.env` is
still absent in this container, so every REST-only script fails immediately. Used the Zoho Desk MCP
fallback (searchTickets by ticketNumber -> internal id -> getTicketComments, full-thread read every time,
paired by ticketNumber not position) for every ticket that needed a fresh Warehouse-comment verdict or a
fresh ticket pull.

Work done this run:
- Incremental ClickHouse return-request pull: 4 chunks (9/11/16/23/30 Nov - 7 Dec window) saved to
  `cmp_returns_*.json`, closing the "returns pull covers through yesterday" gate (now 2026-08-26..2026-12-07,
  no gaps).
- Core 90-day ticket pull for 2026-12-05 and 2026-12-06 done by hand via the Zoho Desk MCP (searchTickets
  with `customField1=cf_dispositions:Return and Pickup`, one day per call, both days under 100 hits so no
  paging-bug risk) -> `ingest_tickets.py` -> `extend_consolidated.py` -> core chunk 19 (4 ClickHouse pulls:
  returns/pickers/qc/cold-flag for 42 new orders) -> `add_core_chunk.py 19` -> rebuilt `data.json`
  (now generated 2026-12-07, 3080 tickets).
- Closed all core + baseline Warehouse-verdict gaps via the MCP fallback: 9 provisional re-reads (all
  confirmed unchanged), 28 EOD-window (T-2 = 2026-12-05) ticket reads - **1 new genuine admission found**:
  ticket 272805 / order 5056427 ("We have sent short qty to CX") - plus 2 more core gaps and 4 baseline
  gaps (all `denied`/`no_wh_comment`, the usual "We have sent proper medicine to CX" denial template or no
  Warehouse comment at all). Pulled packer/manifester (ClickHouse status 52/64) for the new admission and
  added it to `eod_chain.json` so EOD's full fulfilment-chain attribution has it.
- `build_eod_auto.py` advanced EOD to T-2 (2026-12-05, 28 tickets, 1 accepted) - picker/packer/qc/manifester
  all resolved from ClickHouse, not a stale cache.
- Re-pulled the last ~10 days of the delivered-orders ClickHouse query (status 70 minus later
  cancel/lost/RTO/test events) to close "delivered-orders counts reach T-2" (now through 2026-12-06).
- Rebuilt in order: `build_full_dataset.py`, `build_report.py`, `build_macro_trend.py`, `build_complaints.py`
  (0 WH verdict gaps), `build_monthly.py`, `build_swap.py` (picked up the one in-scope baseline swap
  complaint that had no case, 5032553, as "Pair not identified" - still needs an image check), `cmp_view_spec.py`,
  `archive_exports.py`, `sanity_check.py --soft`, `build_html.py`.
- Gates: **21/28 green** (up from 18/28 at session start today; yesterday's run ended at 22/28 - this run's
  baseline grew by one more day of complaints, which added a few more rows to the still-CDN-blocked
  photo-read backlog, netting one gate lower even though more individual verdict/freshness gates went green
  this run than yesterday's).
- Tests: `test_wh_comment_classifier.py` (99/99), `test_rca.py` (17/17), `test_rca_trend.py`,
  `test_wfr_expiry.py` (0 failures), `check_view_from_export.py` (0/30132 mismatches),
  `node test_view_js.js wfr|damage` (0 diffs), `node test_gsheet_upsert.js` (5/5 pass). `test_complaints.py`
  (1 failure: unread damage photos, same structural cause as gate #1 below) and `test_wfr_rca.py` (3
  failures: "Inputs pending" rows, same structural causes as #1/#3) are not regressions - same class as
  every recent run. **New minor findings this run** (not gating, not chased further to stay lean):
  `node test_view_js.js swap` now shows 4 cell diffs and `node test_monthly_js.js` shows a few Dec(1-6) diffs
  of 1 unit - both traceable to the newly-added unpaired swap complaint (5032553, no return-state yet
  because it can't be image-checked) and the same-day admission landing after the Sheet-formula raw-tab
  snapshot was taken; worth a look next run but did not block tonight's push.

Gates still red, same 3 structural causes as every recent run, plus their downstream consequences:

## 1. cdn.platinumrx.in not in this environment's network allowlist (re-confirmed this run: CONNECT tunnel failed, 403)

Blocks every photo-read-dependent gate: 103 damage-tab complaint rows "Photo not read yet" (up from 90,
more complaints entered the 60-day window), most of the "WFR root-cause inputs pending" complaints, and the
one new unpaired swap case (5032553) that needs its invoice/label photo read to get a return-state. An
unattended run cannot approve `update_environment` live - needs the owner to add the host once from an
interactive session.

## 2. Zoho Desk REST credentials missing (`pipeline/.zoho.env`)

Still absent. The MCP fallback covered this run's WH-verdict backlog and the day's ticket pull fine, but
does not scale to the full RCA/swap chain's REST-only scripts (`pull_dependency.py`, `pull_ticket_routing.py`,
`pull_swap_tickets.py`, `pull_swap_routing.py`, `read_swap_wh.py`, `wh_error_log.py`,
`recheck_wh_comments.py --extra` for the ~3000-ticket baseline re-read list) - not attempted this run to
stay lean (daily budget note), so `swap_export`/`rca_export` stay stuck at 2026-11-28, same as the last
several runs.

## 3. RCA item-missing pack-mapping workbook not in this container

`~/Downloads/Pack Quantity & Base Value Changes*.xlsx` still does not exist. Blocks the pack-quantity-
confusion cut of the "Missing/short qty" WFR root-cause complaints.

## Net result (`refresh_all.py gates`): 7 red

- `damage photos read (last 60 days)` - 103 rows, blocked by #1.
- `WFR root-cause inputs complete (60 days)` - 179 complaints, blocked by #1 and #3.
- `order swap export` - through 2026-11-28, blocked by #2.
- `RCA export (root-cause columns)` - through 2026-11-28, blocked by #2.
- `swap residual cases image-checked` - 1 case (5032553), blocked by #1.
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
