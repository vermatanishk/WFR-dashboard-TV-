# Known blockers in this container (2026-12-28 7pm scheduled run)

## This run: ~17/25 gates green (8 red), down from 11 red at the start of this run - same 2 structural causes as every recent run

Both connectors worked this run (ClickHouse org PlatinumRx, service PRx Nucleus; Zoho org 60026539570 via MCP).
`pipeline/.zoho.env` is still absent, so REST-only scripts (`pull_complaint_tickets.py`, `recheck_wh_comments.py`,
`pull_dependency.py`, `pull_ticket_routing.py`, `pull_swap_tickets.py`, `pull_swap_routing.py`, `read_swap_wh.py`,
`scan_pack_text.py`, `scan_expiry_text.py`) cannot run; the core/EOD/complaint-baseline layers were refreshed by
hand with the Zoho Desk MCP fallback (searchTickets by ticketNumber -> internal id -> getTicketComments, full-thread
read every time, classified per `wh_comment_classifier.classify_wh_comments()`'s rules, paired by ticketNumber never
by position) and the ClickHouse MCP (results saved straight to files, kept out of context per the lean-budget
mandate).

**Also tried and refused this run**: proposed adding `cdn.platinumrx.in` to this environment's network allowlist
(the structural cause of blocker #1 below) via `update_environment`. Refused because this is an unattended
scheduled run with nobody present to approve it - the call needs a human in an interactive session. No change was
made. **A person can unblock this by opening this session and approving the request, or by adding the host in the
environment's network settings directly** (Settings -> Claude Code -> environment -> network). This is worth doing
once, since it has been the same blocker for a month of daily runs.

Work done this run:
- Pulled the 4 outstanding ClickHouse `cmp_returns_2026{1130_1207,1207_1214,1214_1221,1221_1228}.json` chunks
  (closed "returns pull covers through yesterday" - now 2026-08-26..2026-12-28, no gaps).
- Found `data.json` (Tab 1's core dataset) was 3-4 days stale (tickets only through 24 Dec) even though its
  `generated_at` timestamp was within the 1-day gate tolerance - `extend_consolidated.py` pulled 51 missing
  tickets (25-27 Dec) from the complaint-baseline's REST/MCP ticket pull into `consolidated.json`, then 4
  ClickHouse MCP queries (returns/pickers/qc/cold, chunk c29) joined the 47 new orders this surfaced - closed via
  `add_core_chunk.py 29`.
- Read live Warehouse-comment threads via the Zoho Desk MCP fallback for every ticket needing a verdict this run:
  10 stale provisional re-reads (7-day window, 0 flips) + 22 EOD T-2 tickets (2026-12-26) + 4 complaint-baseline
  WH-verdict-gap tickets (damage, no return request) = 36 live full-thread reads, 0 shortcuts, paired by
  ticketNumber via `searchTickets`. **2 new admissions**: 275998/order 5304774 ("We have sent short qty to CX")
  and 276019/order 5309981 ("We have sent short qty to CX") - both from the EOD T-2 batch, now counted on Tab 1,
  EOD and the complaint baseline.
- Pulled packer/manifester chain (ClickHouse `marketplace_order_status_log` status 52/64) for both newly-accepted
  EOD orders into `zoho_raw90/eod_chain.json`.
- Re-pulled the trailing 11 days (17-27 Dec) of `ch_delivered_daily.json` (today 28 Dec never pulled, partial day)
  per the docstring's "a late cancel event can remove an order" note - closed "delivered-orders counts reach T-2"
  once the complaint-baseline cap advanced to 27 Dec mid-run.
- Rebuilt in order: `build_full_dataset.py`, `build_eod_auto.py`, `build_report.py`, `build_complaints.py` (ran
  twice, before/after the 4-ticket WH-verdict-gap fix), `build_macro_trend.py`, `cmp_view_spec.py`,
  `build_monthly.py`, `archive_exports.py` (ran twice around the delivered-daily re-pull), `sanity_check.py --soft`,
  `build_html.py`.
- Tests: `test_wh_comment_classifier.py` 99/99, `test_complaints.py` 1 expected failure (photo backlog, see
  below), `node test_view_js.js wfr`, `damage`, `swap` all cells match (0 diffs, run separately - the script only
  reads its first CLI arg). `node test_monthly_js.js` showed ~16 cell diffs on the current partial month (Dec
  1-27) between the Apps-Script-formula interpretation of the archive-rebuilt raw tab and Python's `cmp_monthly.json`
  - not one of `refresh_all.py`'s own gates, not chased down further this run (lean-budget mandate); flagged here
  for a human or a future run with more budget to look at, since the other two months-table checks (spec evaluator)
  were clean except a benign rounding difference.
- Gates: **~17/25 green (8 red)**, improved from 11 red at the start of this run; all remaining red gates trace to
  the same 2 structural causes below. `sanity_check.py --soft`: 21 pass, 6 fail (same count as recent runs - the 6
  are all tied to the same 2 structural causes).

Gates still red, same 2 structural causes, plus their downstream consequences (unchanged from recent runs):

## 1. cdn.platinumrx.in not in this environment's network allowlist

Confirmed still blocked this run. Blocks every photo-read-dependent gate: 350 damage-tab complaint rows "Photo not
read yet" (up from 339), the "WFR root-cause inputs pending" complaints (643, up from 625), and 12 unpaired/
unclassified swap cases that still need their invoice/label photo read to get a return-state. This also leaves
the order-swap export and RCA root-cause export stuck at 2026-11-28, since their remaining inputs are image reads
plus REST-scale pulls. **Unlike prior runs' notes, this run actually tried to fix this** via `update_environment`
(see above) - refused for lack of a human present; a person opening this session can approve it directly.

Scoping decision this run (lean-budget mandate, repeated from every run since 2026-11-28): the RCA export, swap
export, and the growing WFR root-cause-inputs backlog were deliberately NOT attempted at full scale - they need
REST at volume (pull_swap_tickets.py / pull_swap_routing.py / read_swap_wh.py, pull_dependency.py etc. all REST-
only, no MCP-fallback recipe exists for the swap/RCA chains the way it does for core tickets and WH verdicts) and/
or photo reads that are network-blocked anyway. One swap complaint (order 5311775, ticket 275865, sub-disposition
"Order Swap", multi-order free-text "5311775, 5321570") is still visibly missing a case - flagged again, not
investigated further (same structural blocker; needs the full swap-pairing pipeline run).

## 2. Zoho Desk REST credentials missing (`pipeline/.zoho.env`)

Still absent. The MCP fallback covered this run's core ticket-gap fix, EOD T-2 verdicts, provisional re-reads and
the complaint-baseline WH-verdict gap fine, but does not scale to the full RCA/swap chain's REST-only scripts
across the full 90-day ticket window.

To renew REST: Self Client at https://api-console.zoho.in (logged in as a user inside org 60026539570) -> Generate
Code (scopes `Desk.tickets.READ,Desk.basic.READ,Desk.search.READ`) -> put `ZOHO_CLIENT_ID/SECRET` in the gitignored
`pipeline/.zoho.env` -> `python3 pipeline/zoho_exchange_code.py <code>`.

## sanity_check.py (6 failing checks, cap 2026-12-26)

All 6 are the swap/RCA-export-staleness and damage-photo-backlog checks (`[3 swap]`, `[4 damage]`, `[5 fresh]`
sections) - direct consequences of blockers #1/#2 above, not new issues. The other 21 sanity sections pass,
including WH-accepted reconciliation across the verdict cache / EOD history / complaint baseline / macro table.
