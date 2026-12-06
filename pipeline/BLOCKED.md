# Known blockers in this container (2026-12-06 7pm scheduled run)

## This run: gates down to 6 red (from 10) - ClickHouse + Zoho Desk MCP connectors only, REST still down

Both connectors worked (ClickHouse org PlatinumRx, Zoho org 60026539570 via MCP). `pipeline/.zoho.env` is
still absent in this container, so every REST-only script fails immediately. Used the Zoho Desk MCP
fallback (searchTickets by ticketNumber -> internal id -> getTicketComments, full-thread read every time,
paired by ticketNumber not position) for every ticket that needed a fresh Warehouse-comment verdict.

Work done this run:
- Sunday full 60-day ClickHouse return-request re-pull for the complaint baseline (9 chunks, 2026-10-07 ..
  2026-12-06) -> returns pull now covers 2026-08-26..2026-12-06 with no gaps.
- Via Zoho Desk MCP: read full comment threads and cached verdicts for 25 core-dataset tickets newly past
  T-2, 10 provisional (`no_wh_comment`/`unrecognized`) re-reads, and 3 complaint-baseline "Verdict not read
  (gap)" tickets - 38 tickets total, paired by ticketNumber -> internal id -> getTicketComments each time.
  2 genuine new admissions found: 272604/order 5038214 ("we have sent short qty to CX"), 272631/order
  5022726 ("we have sent short qty to CX") - the rest denied (overwhelmingly the "We have sent proper
  medicine to CX" template), no_wh_comment, or unrecognized (2: "Not related to our inventory" /
  "Footage not found because it's old order").
- Pulled packer/manifester (ClickHouse `marketplace_order_status_log` status 52/64) for the 2 newly-admitted
  EOD orders, added to `eod_chain.json`; `build_eod_auto.py` advanced EOD to T-2 (2026-12-04, 23 tickets, 2
  accepted) - spot-checked picker/packer/qc/manifester usernames against location (_DEL/_LKO), matched.
  Picker resolved via ClickHouse `warehouse_warehouse_scan_log` max-pick-count join (not read from a stale
  cache).
- Re-pulled 11 days (2026-11-25..2026-12-05) of the ClickHouse delivered-orders query (status 70 minus
  later cancel/lost/RTO/test events) to close the "delivered-orders counts reach T-2" gate.
- Rebuilt in order: `build_full_dataset.py`, `build_report.py`, `build_eod_auto.py`, `build_macro_trend.py`,
  `build_complaints.py` (0 WH verdict gaps after the MCP reads), `build_monthly.py`, `cmp_view_spec.py`,
  `archive_exports.py`, `sanity_check.py --soft`, `build_html.py`.
- Gates: 22/28 green (was 18/28 at session start). Newly green this run: "core WH verdicts read",
  "core provisional verdicts re-read", "EOD tab date = T-2", "returns pull covers through yesterday",
  "delivered-orders counts reach T-2".
- Tests run clean: `test_wh_comment_classifier.py` (99/99), `test_rca.py` (17/17), `test_rca_trend.py`,
  `test_wfr_expiry.py` (0 failures), `node test_view_js.js wfr|damage|swap` (0 diffs across 30000+ cells).
  `test_complaints.py` (1 failure, unread damage photos - same structural cause as gate #1 below, not a
  regression) and `test_wfr_rca.py`/sanity_check.py's remaining fails are the same 3 structural causes as
  every recent run.

Gates still red, same 3 structural causes as every recent run, plus their downstream consequences:

## 1. cdn.platinumrx.in not in this environment's network allowlist (re-confirmed this run: CONNECT tunnel failed, 403)

Blocks every photo-read-dependent gate: 90 damage-tab complaint rows "Photo not read yet" (up from 75, more
complaints entered the 60-day window), most of the "WFR root-cause inputs pending" complaints. An unattended
run cannot approve `update_environment` live - needs the owner to add the host once from an interactive
session.

## 2. Zoho Desk REST credentials missing (`pipeline/.zoho.env`)

Still absent. The MCP fallback covered this run's WH-verdict backlog (38 tickets) fine, but does not scale
to the full RCA/swap chain's REST-only scripts (`pull_dependency.py`, `pull_ticket_routing.py`,
`pull_swap_tickets.py`, `pull_swap_routing.py`, `read_swap_wh.py`, `wh_error_log.py`,
`recheck_wh_comments.py --extra` for the ~3000-ticket baseline re-read list) - not attempted this run to
stay lean (daily budget note), so `swap_export`/`rca_export` stay stuck at 2026-11-28, same as the last
several runs.

## 3. RCA item-missing pack-mapping workbook not in this container

`~/Downloads/Pack Quantity & Base Value Changes*.xlsx` still does not exist. Blocks the pack-quantity-
confusion cut of the "Missing/short qty" WFR root-cause complaints.

## Net result (`refresh_all.py gates`): 6 red

- `damage photos read (last 60 days)` - 90 rows, blocked by #1.
- `WFR root-cause inputs complete (60 days)` - 159 complaints, blocked by #1 and #3.
- `order swap export` - through 2026-11-28, blocked by #2.
- `RCA export (root-cause columns)` - through 2026-11-28, blocked by #2.
- `Zoho Desk access` - blocked by #2 (this gate checks REST directly, not the MCP fallback).
- `sanity_check.py` - 4 failing checks, all downstream of #1/#2.

## For the owner

Same asks as every recent run:
1. **Network**: approve the `cdn.platinumrx.in` allowlist prompt once interactively (or add the host in
   environment settings) - fixes every photo-read backlog permanently, which unblocks most of the rest.
2. **Zoho REST**: a persistence mechanism for `pipeline/.zoho.env`, or periodic interactive runs, to let the
   full RCA/swap chain run unattended.
3. The pack-mapping workbook needs to live somewhere this container can read it.

This routine is healthy given what the MCP connectors and ClickHouse alone can reach; the remaining reds
are the same 3 external/structural asks that have recurred for weeks and need a one-time owner action each.
