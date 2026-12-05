# Known blockers in this container (2026-12-05 7pm scheduled run)

## This run: gates down to 6 red (from 10) - ClickHouse + Zoho Desk MCP connectors only, REST still down

Both connectors worked (ClickHouse org PlatinumRx, Zoho org 60026539570 via MCP). `pipeline/.zoho.env` is
still absent in this container, so every REST-only script fails immediately. Used the Zoho Desk MCP
fallback (searchTickets by ticketNumber -> internal id -> getTicketComments, full-thread read every time,
paired by ticketNumber not position - and by href-embedded ticket id wherever a comment carried an
attachment, as a second check against mis-pairing) for every ticket that needed a fresh Warehouse-comment
verdict or a fresh ticket pull.

Work done this run (kept lean per the daily-budget note - no full dumps, ClickHouse results written straight
to files via the auto-save mechanism, no re-reads of large JSON):
- Pulled the 4 missing 7-day ClickHouse return chunks (7 Nov - 5 Dec) for the complaint baseline -> returns
  pull now covers 2026-08-26..2026-12-05 with no gaps.
- Pulled 4 days (1-4 Dec) of Zoho complaint tickets via the MCP day-pull recipe (`ingest_tickets.py`,
  customField1 "Return and Pickup") -> `cmp_zoho_tickets.json` pulled_at now today.
- `extend_consolidated.py` pulled those days' tickets into the main 90-day dataset -> 59 new tickets, 54 new
  order_ids. Pulled their returns/pickers/QC/cold-flag via ClickHouse MCP and added core chunk 18
  (`add_core_chunk.py 18`), then rebuilt `build_full_dataset.py` / `build_report.py` / `build_macro_trend.py`.
- Via Zoho Desk MCP: read full comment threads and cached verdicts for 31 core-dataset tickets newly past
  T-2, 13 provisional (`no_wh_comment`/`unrecognized`) re-reads (last 7 days), and 7 complaint-baseline
  "Verdict not read (gap)" tickets - 51 tickets total. 3 genuine new admissions found: 272392/order 5003454
  ("we have sent short qty to CX"), 272428/order 4983310 ("we have sent short qty to CX"), 272473/order
  4928129 ("we have sent wrong sku to CX") - the rest denied (overwhelmingly the "We have sent proper
  medicine to CX" template) or no_wh_comment.
- Pulled packer/manifester (ClickHouse `marketplace_order_status_log` status 52/64) for the 2 newly-admitted
  EOD orders and added them to `eod_chain.json`; `build_eod_auto.py` advanced EOD to T-2 (2026-12-03, 27
  tickets, 2 accepted).
- Pulled the ClickHouse delivered-order count query for 2026-11-25..2026-12-04 (10-day re-pull per the
  `build_monthly.py` docstring) to close the "delivered-orders counts reach T-2" gate.
- Rebuilt in order: `build_full_dataset.py`, `build_report.py`, `build_eod_auto.py`, `build_macro_trend.py`,
  `build_complaints.py` (now 0 WH verdict gaps), `build_monthly.py`, `cmp_view_spec.py`, `archive_exports.py`,
  `sanity_check.py --soft`, `build_html.py`.
- Gates now green (22/28 -> down to 6 red): added "core provisional verdicts re-read", "EOD tab date = T-2",
  "returns pull", "zoho complaint tickets", "delivered-orders counts" and "archive intact" to the green list
  this run.
- Tests run clean: `test_wh_comment_classifier.py` (99/99), `test_rca.py` (17/17), `test_rca_trend.py`,
  `test_wfr_expiry.py` (0 failures), `node test_view_js.js wfr|damage|swap` (0 diffs across 30000+ cells),
  `check_view_from_export.py` (0 mismatches/30132 cells). `test_wfr_rca.py` (3 failures, "Inputs pending")
  and `test_complaints.py` (1 failure, unread damage photos) are the same structural cause as the gates
  below, not a regression.

Gates still red, same 3 structural causes as every recent run, plus their downstream consequences:

## 1. cdn.platinumrx.in not in this environment's network allowlist (re-confirmed this run)

`curl https://cdn.platinumrx.in/` -> CONNECT tunnel failed, 403 through the agent proxy (no rule allows
this host). Blocks every photo-read-dependent gate: 75 damage-tab complaint rows "Photo not read yet", most
of the 124 "WFR root-cause inputs pending" complaints (expiry/wrong-medicine photo reads). An unattended run
cannot approve `update_environment` live - needs the owner to add the host once from an interactive session.

## 2. Zoho Desk REST credentials missing (`pipeline/.zoho.env`)

Still absent. The MCP fallback covered this run's full WH-verdict backlog (51 tickets) and the complaint
ticket pull fine, but does not scale to the full RCA/swap chain's REST-only scripts (`pull_dependency.py`,
`pull_ticket_routing.py`, `pull_swap_tickets.py`, `pull_swap_routing.py`, `read_swap_wh.py`,
`scan_pack_text.py`, `scan_expiry_text.py`, `wh_error_log.py`, `recheck_wh_comments.py --extra` for the
~3000-ticket baseline re-read list) - not attempted this run to stay lean, so `swap_export`/`rca_export`
stay stuck at 2026-11-28 (same as the last several runs).

## 3. RCA item-missing pack-mapping workbook not in this container

`~/Downloads/Pack Quantity & Base Value Changes*.xlsx` still does not exist (no `~/Downloads` directory at
all). Blocks the pack-quantity-confusion cut of the "Missing/short qty" WFR root-cause complaints.

## Net result (`refresh_all.py gates`): 6 red

- `damage photos read (last 60 days)` - 75 rows, blocked by #1.
- `WFR root-cause inputs complete (60 days)` - 124 complaints, blocked by #1 and #3.
- `order swap export` - through 2026-11-28, blocked by #2.
- `RCA export (root-cause columns)` - through 2026-11-28, blocked by #2.
- `Zoho Desk access` - blocked by #2 (this gate checks REST directly, not the MCP fallback).
- `sanity_check.py` - 4 failing checks, all downstream of #1/#2: the damage-photo backlog, and
  `swap_export`/`rca_export` sitting at 2026-11-28 instead of T-2.

## For the owner

Same asks as every recent run:
1. **Network**: approve the `cdn.platinumrx.in` allowlist prompt once interactively (or add the host in
   environment settings) - fixes every photo-read backlog permanently, which unblocks most of the rest.
2. **Zoho REST**: a persistence mechanism for `pipeline/.zoho.env`, or periodic interactive runs, to let the
   full RCA/swap chain run unattended.
3. The pack-mapping workbook needs to live somewhere this container can read it.

This routine is healthy given what the MCP connectors and ClickHouse alone can reach; the remaining reds
are the same 3 external/structural asks that have recurred for weeks and need a one-time owner action each.
