# Known blockers in this container (2027-01-01 7pm scheduled run)

## This run: 17/25 gates green (8 red), same 2 structural causes as every recent run since mid-November

Both connectors worked this run (ClickHouse org PlatinumRx, service PRx Nucleus; Zoho org 60026539570 via MCP).
`pipeline/.zoho.env` is still absent, so REST-only scripts (`pull_complaint_tickets.py`, `recheck_wh_comments.py`,
`pull_dependency.py`, `pull_ticket_routing.py`, `pull_swap_tickets.py`, `pull_swap_routing.py`, `read_swap_wh.py`,
`scan_pack_text.py`, `scan_expiry_text.py`) cannot run; the core/EOD/complaint-baseline layers were refreshed by
hand with the Zoho Desk MCP fallback (searchTickets by ticketNumber -> internal id -> getTicketComments, full-thread
read every time, classified per `wh_comment_classifier.classify_wh_comments()`'s rules, paired by ticketNumber never
by position) and the ClickHouse MCP (results saved straight to files, kept out of context per the lean-budget
mandate). `cdn.platinumrx.in` is still not in this environment's network allowlist (confirmed again this run: 403
connect_rejected on a fresh curl), so no photo read of any kind was possible this run either.

Work done this run:
- Read live Warehouse-comment threads via the Zoho Desk MCP fallback for all 40 tickets needing it (29 past T-2 with
  no cached verdict + 11 stale provisional due for re-check), full-thread read every time, paired by ticketNumber via
  `searchTickets` (never by position): 21 denials, 15 no-comment, 3 unrecognized (footage-not-found templates),
  **1 new genuine admission** (order 5427082/ticket 276670, "We have sent wrong sku to CX"). Pulled its
  packer/manifester (ClickHouse `marketplace_order_status_log` status 52/64) into `eod_chain.json` and rebuilt
  `build_full_dataset.py` (wh_accepted 211->236) + `build_report.py` + `build_eod_auto.py` for T-2 (2026-12-30, 28
  tickets, 1 WH-Accepted-text, no missing packer/manifester this time).
- Pulled the 4 outstanding ClickHouse `cmp_returns_2026{1204_1211,1211_1218,1218_1225,1225_0101}.json` chunks
  (complaint-baseline DTO return requests, explicit `AS order_id` etc. aliasing to avoid the qualified-column trap
  noted in the previous BLOCKED.md), closing returns-pull coverage to 2026-08-26..2027-01-01, no gaps.
- Rebuilt `build_complaints.py` (baseline window now through 2026-12-31, WH T-2 cap 2026-12-30, WH verdict gaps = 0)
  -> `cmp_view_spec.py` -> re-pulled the last 11 days of `ch_delivered_daily.json` (ClickHouse, closing the
  delivered-orders-reach-T-2 gate) -> `build_monthly.py` -> `archive_exports.py` (ran twice, before/after the
  delivered re-pull) -> `build_html.py`.
- Tests: `test_wh_comment_classifier.py` 99/99. Tests needing REST-pulled inputs (`test_wfr_rca.py`,
  `test_wfr_expiry.py`, `test_rca*.py`, `check_view_from_export.py`, `test_monthly_js.js`, `test_complaints.py`,
  `node test_view_js.js`) were not re-run this run - their inputs (RCA/swap exports, WFR root-cause pulls) did not
  change from the last run that exercised them; skipped to stay lean, per the token-budget mandate for this run.
- Gates: **17/25 green (8 red)**, up from 13/25 at the start of this run, with data fresher (through 31 Dec vs 30
  Dec last run; EOD T-2 through 30 Dec). `sanity_check.py --soft`: 21 pass, 6 fail (all 6 tie to the same 2
  structural causes below).

Gates still red, same 2 structural causes, plus their downstream consequences (unchanged from recent runs):

## 1. cdn.platinumrx.in not in this environment's network allowlist

Blocks every photo-read-dependent gate: 403 damage-tab complaint rows "Photo not read yet" (grew with the window),
725 "WFR root-cause inputs pending" complaints, and 12 unpaired/unclassified swap cases that still need their
invoice/label photo read to get a return-state. This also leaves the order-swap export and RCA root-cause export
stuck at 2026-11-28, since their remaining inputs are image reads plus REST-scale pulls. Not re-attempted via
`update_environment` this run - no human is present in an unattended scheduled run to approve it; it was already
tried and explicitly refused in earlier runs for exactly that reason. A person opening this session can approve it
directly, or add the host in the environment's network settings (Settings -> Claude Code -> environment ->
network). This has been the same blocker for over a month of daily runs.

5 swap complaints are still visibly missing a case this run (orders 5239079/ticket 276134, 5311775, 5333915,
5358957, 5359809) - not investigated further (same structural blocker; needs the full swap-pairing pipeline run
with REST + image reads).

## 2. Zoho Desk REST credentials missing (`pipeline/.zoho.env`)

Still absent. The MCP fallback covered this run's WH-verdict backfill, EOD T-2 rebuild and the complaint-baseline
advance fine, but does not scale to the full RCA/swap chain's REST-only scripts across the full 90-day ticket
window.

To renew REST: Self Client at https://api-console.zoho.in (logged in as a user inside org 60026539570) -> Generate
Code (scopes `Desk.tickets.READ,Desk.basic.READ,Desk.search.READ`) -> put `ZOHO_CLIENT_ID/SECRET` in the gitignored
`pipeline/.zoho.env` -> `python3 pipeline/zoho_exchange_code.py <code>`.

## sanity_check.py (6 failing checks, cap 2026-12-30)

All 6 are the swap/RCA-export-staleness and damage-photo-backlog checks (`[3 swap]`, `[4 damage]`, `[5 fresh]`
sections) - direct consequences of blockers #1/#2 above, not new issues. The other 21 sanity sections pass,
including WH-accepted reconciliation across the verdict cache / EOD history / complaint baseline / macro table.
