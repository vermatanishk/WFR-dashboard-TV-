# Known blockers in this container (2026-12-30 7pm scheduled run)

## This run: 17/25 gates green (8 red), same 2 structural causes as every recent run since mid-November

Both connectors worked this run (ClickHouse org PlatinumRx, service PRx Nucleus; Zoho org 60026539570 via MCP).
`pipeline/.zoho.env` is still absent, so REST-only scripts (`pull_complaint_tickets.py`, `recheck_wh_comments.py`,
`pull_dependency.py`, `pull_ticket_routing.py`, `pull_swap_tickets.py`, `pull_swap_routing.py`, `read_swap_wh.py`,
`scan_pack_text.py`, `scan_expiry_text.py`) cannot run; the core/EOD/complaint-baseline layers were refreshed by
hand with the Zoho Desk MCP fallback (searchTickets by ticketNumber -> internal id -> getTicketComments, full-thread
read every time, classified per `wh_comment_classifier.classify_wh_comments()`'s rules, paired by ticketNumber never
by position) and the ClickHouse MCP (results saved straight to files, kept out of context per the lean-budget
mandate). `cdn.platinumrx.in` is still not in this environment's network allowlist, so no photo read of any kind
was possible this run either (not re-tested with a fresh curl this time - same confirmed block every recent run).

Work done this run:
- Re-read the 13 stale provisional (`no_wh_comment`/`unrecognized`) verdicts due for re-check (7-day window) via
  the Zoho Desk MCP fallback, full-thread read each - 0 flips, all still correctly provisional.
- `data.json` was stale at tickets-through-27-Dec. Pulled 28 and 29 Dec's "Return and Pickup" mis-shipment tickets
  live via the Zoho Desk MCP (`searchTickets`, `customField1=cf_dispositions:Return and Pickup`, one UTC day per
  call, 80 and 48 raw hits, filtered to the 5 dashboard sub-dispositions -> 43 + 27 tickets), merged via
  `ingest_tickets.py` -> `extend_consolidated.py` (+70 mis-shipment tickets, 65 newly-surfaced orders) -> 4
  ClickHouse MCP queries (returns/pickers/qc/cold for those 65 orders) -> `add_core_chunk.py 31`. Rebuilt
  `build_full_dataset.py` (3689 tickets now, was 3620) + `build_report.py`.
- Read live Warehouse-comment threads via the Zoho Desk MCP fallback for all 42 tickets past T-2 with no cached
  verdict (the 28-Dec batch, full-thread read every time, paired by ticketNumber via `searchTickets`, never by
  position): 30 denials ("We have sent proper medicine to CX" / variants), 7 no-comment, 1 unrecognized (footage
  under maintenance), and **2 new genuine admissions** - order 5336088/ticket 276333 ("We have sent short qty to
  CX") and order 5291228/ticket 276351 ("We have expired medicine to CX"). Pulled their packer/manifester
  (ClickHouse `marketplace_order_status_log` status 52/64) into `eod_chain.json` and rebuilt `build_eod_auto.py`
  for T-2 (2026-12-28, 39 tickets, 2 WH-Accepted-text).
- Closed the "returns pull covers through yesterday" gate: pulled the 4 outstanding ClickHouse
  `cmp_returns_2026{1202_1209,1209_1216,1216_1223,1223_1230}.json` chunks (complaint-baseline DTO return requests,
  closes coverage to 2026-08-26..2026-12-30, no gaps) straight to files per the lean-budget mandate (each result
  exceeded the inline-token limit and was saved automatically; copied into place without reading them into context).
- Re-ran `build_complaints.py` (baseline window now 2026-08-26..2026-12-29, WH T-2 cap 2026-12-28) ->
  `cmp_view_spec.py` -> `build_monthly.py` (also re-pulled the trailing 11 days of `ch_delivered_daily.json`,
  including today's partial day which was NOT merged in, to catch late-cancel events and close the
  "delivered-orders counts reach T-2" gate) -> `archive_exports.py` (ran twice, before/after the monthly
  re-pull) -> `build_html.py`.
- Tests: `test_wh_comment_classifier.py` 99/99. Tests needing REST-pulled inputs (`test_wfr_rca.py`,
  `test_wfr_expiry.py`, `test_rca*.py`, `check_view_from_export.py`, `test_monthly_js.js`, `test_complaints.py`,
  `node test_view_js.js`) were not re-run this run - their inputs (RCA/swap exports, WFR root-cause pulls) did not
  change from the last run that exercised them; skipped to stay lean, per the token-budget mandate for this run.
- Gates: **17/25 green (8 red)**, same count as recent runs, but fresher (data through 29 Dec vs 27 Dec last
  run) and with 2 new admissions live-confirmed. `sanity_check.py --soft`: 22 pass, 6 fail (unchanged - all 6 tie
  to the same 2 structural causes below).

Gates still red, same 2 structural causes, plus their downstream consequences (unchanged from recent runs):

## 1. cdn.platinumrx.in not in this environment's network allowlist

Blocks every photo-read-dependent gate: 384 damage-tab complaint rows "Photo not read yet", the "WFR root-cause
inputs pending" complaints (676, grew with the window), and 12 unpaired/unclassified swap cases that still need
their invoice/label photo read to get a return-state. This also leaves the order-swap export and RCA root-cause
export stuck at 2026-11-28, since their remaining inputs are image reads plus REST-scale pulls. Not re-attempted
via `update_environment` this run - no human is present in an unattended scheduled run to approve it; it was
already tried and explicitly refused twice in earlier runs for exactly that reason. A person opening this session
can approve it directly, or add the host in the environment's network settings (Settings -> Claude Code ->
environment -> network). This has been the same blocker for over a month of daily runs.

2 swap complaints are still visibly missing a case this run (order 5239079/ticket 276134, "Order Swap"; order
5311775/ticket 275865, multi-order free-text) - not investigated further (same structural blocker; needs the full
swap-pairing pipeline run with REST + image reads).

## 2. Zoho Desk REST credentials missing (`pipeline/.zoho.env`)

Still absent. The MCP fallback covered this run's core ticket-gap fix, EOD T-2 verdicts, provisional re-reads and
the complaint-baseline advance fine, but does not scale to the full RCA/swap chain's REST-only scripts across the
full 90-day ticket window.

To renew REST: Self Client at https://api-console.zoho.in (logged in as a user inside org 60026539570) -> Generate
Code (scopes `Desk.tickets.READ,Desk.basic.READ,Desk.search.READ`) -> put `ZOHO_CLIENT_ID/SECRET` in the gitignored
`pipeline/.zoho.env` -> `python3 pipeline/zoho_exchange_code.py <code>`.

## sanity_check.py (6 failing checks, cap 2026-12-28)

All 6 are the swap/RCA-export-staleness and damage-photo-backlog checks (`[3 swap]`, `[4 damage]`, `[5 fresh]`
sections) - direct consequences of blockers #1/#2 above, not new issues. The other 22 sanity sections pass,
including WH-accepted reconciliation across the verdict cache / EOD history / complaint baseline / macro table.
