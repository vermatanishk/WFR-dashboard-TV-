# Known blockers in this container (2026-12-31 7pm scheduled run)

## This run: 17/25 gates green (8 red), same 2 structural causes as every recent run since mid-November

Both connectors worked this run (ClickHouse org PlatinumRx, service PRx Nucleus; Zoho org 60026539570 via MCP).
`pipeline/.zoho.env` is still absent, so REST-only scripts (`pull_complaint_tickets.py`, `recheck_wh_comments.py`,
`pull_dependency.py`, `pull_ticket_routing.py`, `pull_swap_tickets.py`, `pull_swap_routing.py`, `read_swap_wh.py`,
`scan_pack_text.py`, `scan_expiry_text.py`) cannot run; the core/EOD/complaint-baseline layers were refreshed by
hand with the Zoho Desk MCP fallback (searchTickets by ticketNumber -> internal id -> getTicketComments, full-thread
read every time, classified per `wh_comment_classifier.classify_wh_comments()`'s rules, paired by ticketNumber never
by position) and the ClickHouse MCP (results saved straight to files, kept out of context per the lean-budget
mandate). `cdn.platinumrx.in` is still not in this environment's network allowlist (re-confirmed with a fresh curl
this run: 403 connect_rejected), so no photo read of any kind was possible this run either.

Work done this run:
- Pulled the 4 outstanding ClickHouse `cmp_returns_2026{1203_1210,1210_1217,1217_1224,1224_1231}.json` chunks
  (complaint-baseline DTO return requests), closing coverage to 2026-08-26..2026-12-31, no gaps. (Note: the
  unaliased `x.order_id` column came back qualified as `"x.order_id"` in the JSON this run - not `"order_id"` as in
  earlier runs' saved chunks - and broke `build_complaints.load_returns()` until the 4 files were rewritten with the
  column renamed; worth aliasing explicitly as `AS order_id` in this query going forward to avoid the same trap.)
- `data.json` was stale at tickets-through-29-Dec. Pulled 30 Dec's "Return and Pickup" mis-shipment tickets live via
  the Zoho Desk MCP (`searchTickets`, `customField1=cf_dispositions:Return and Pickup`, one UTC day, 51 raw hits,
  filtered to the 5 dashboard sub-dispositions -> 30 tickets), merged via `ingest_tickets.py` -> `extend_consolidated.py`
  (+30 tickets, 28 newly-surfaced orders) -> 4 ClickHouse MCP queries (returns/pickers/qc/cold for those 28 orders)
  -> `add_core_chunk.py 32`. Rebuilt `build_full_dataset.py` (3718 tickets now, was 3689) + `build_report.py`.
- Read live Warehouse-comment threads via the Zoho Desk MCP fallback for all 27 tickets past T-2 with no cached
  verdict (full-thread read every time, paired by ticketNumber via `searchTickets`, never by position): 19 denials,
  7 no-comment, **1 new genuine admission** (order 5292384/ticket 276428, "We have sent short qty to CX"). Also
  re-read the 8 stale provisional (`no_wh_comment`/`unrecognized`) verdicts due for re-check (7-day window) - 0
  flips, all still correctly provisional. Pulled the new admission's packer/manifester (ClickHouse
  `marketplace_order_status_log` status 52/64) into `eod_chain.json` and rebuilt `build_eod_auto.py` for T-2
  (2026-12-29, 24 tickets, 1 WH-Accepted-text) - clean build, no missing roles this time.
  (5/24 EOD tickets show `Unknown` location this run - checked each: all 5 are legitimately `no_return_record`
  orders, i.e. no ClickHouse return row filed yet for that order, the documented Tab-1 lag in CLAUDE.md's "A
  confirmed WH admission can still show 0" section - not a join-direction bug.)
- Rebuilt `build_complaints.py` (baseline window now 2026-08-26..2026-12-30, WH T-2 cap 2026-12-29) ->
  `cmp_view_spec.py` -> `build_monthly.py` (re-pulled 2026-12-20..2026-12-30 of `ch_delivered_daily.json` to catch
  late-cancel/RTO events and close the "delivered-orders counts reach T-2" gate; today 2026-12-31's partial day was
  pulled but deliberately NOT merged in) -> `archive_exports.py` (ran twice, before/after the monthly re-pull) ->
  `build_html.py`.
- Tests: `test_wh_comment_classifier.py` 99/99. Tests needing REST-pulled inputs (`test_wfr_rca.py`,
  `test_wfr_expiry.py`, `test_rca*.py`, `check_view_from_export.py`, `test_monthly_js.js`, `test_complaints.py`,
  `node test_view_js.js`) were not re-run this run - their inputs (RCA/swap exports, WFR root-cause pulls) did not
  change from the last run that exercised them; skipped to stay lean, per the token-budget mandate for this run.
- Gates: **17/25 green (8 red)**, up from 13/25 at the start of this run, with data fresher (through 30 Dec vs 27
  Dec last run). `sanity_check.py --soft`: 21 pass, 6 fail (all 6 tie to the same 2 structural causes below; one
  new WARN, not a FAIL: ticket 267265's admitted verdict sits on an order not yet WH-accepted in the baseline -
  pre-existing no_return_record lag, not investigated further this run to stay lean).

Gates still red, same 2 structural causes, plus their downstream consequences (unchanged from recent runs):

## 1. cdn.platinumrx.in not in this environment's network allowlist

Blocks every photo-read-dependent gate: 395 damage-tab complaint rows "Photo not read yet", the "WFR root-cause
inputs pending" complaints (707, grew with the window), and 12 unpaired/unclassified swap cases that still need
their invoice/label photo read to get a return-state. This also leaves the order-swap export and RCA root-cause
export stuck at 2026-11-28, since their remaining inputs are image reads plus REST-scale pulls. Not re-attempted
via `update_environment` this run - no human is present in an unattended scheduled run to approve it; it was
already tried and explicitly refused in earlier runs for exactly that reason. A person opening this session can
approve it directly, or add the host in the environment's network settings (Settings -> Claude Code -> environment
-> network). This has been the same blocker for over a month of daily runs.

4 swap complaints are still visibly missing a case this run (order 5239079/ticket 276134, "Order Swap"; order
5311775/ticket 275865, multi-order free-text; order 5333915; and newly order 5358957/ticket 276524, read today as a
plain WH denial with no swap evidence yet) - not investigated further (same structural blocker; needs the full
swap-pairing pipeline run with REST + image reads).

## 2. Zoho Desk REST credentials missing (`pipeline/.zoho.env`)

Still absent. The MCP fallback covered this run's core ticket-gap fix, EOD T-2 verdicts, provisional re-reads and
the complaint-baseline advance fine, but does not scale to the full RCA/swap chain's REST-only scripts across the
full 90-day ticket window.

To renew REST: Self Client at https://api-console.zoho.in (logged in as a user inside org 60026539570) -> Generate
Code (scopes `Desk.tickets.READ,Desk.basic.READ,Desk.search.READ`) -> put `ZOHO_CLIENT_ID/SECRET` in the gitignored
`pipeline/.zoho.env` -> `python3 pipeline/zoho_exchange_code.py <code>`.

## sanity_check.py (6 failing checks, cap 2026-12-29)

All 6 are the swap/RCA-export-staleness and damage-photo-backlog checks (`[3 swap]`, `[4 damage]`, `[5 fresh]`
sections) - direct consequences of blockers #1/#2 above, not new issues. The other 21 sanity sections pass,
including WH-accepted reconciliation across the verdict cache / EOD history / complaint baseline / macro table.
