# Known blockers in this container (2026-12-10 7pm scheduled run)

## This run: 24/31 gates green (7 red) - ClickHouse + Zoho Desk MCP connectors only, REST still down

Both connectors worked (ClickHouse org PlatinumRx, Zoho org 60026539570 via MCP). `pipeline/.zoho.env` is
still absent in this container, so every REST-only script fails immediately. Used the Zoho Desk MCP
fallback (searchTickets by ticketNumber -> internal id -> getTicketComments, full-thread read every time,
paired by ticketNumber not position) for every ticket that needed a fresh Warehouse-comment verdict, and
replicated `pull_complaint_tickets.py`'s exact hourly-window / dedupe-by-ticketNumber logic by hand via
`searchTickets` (3-hour windows; none hit the 100-row cap so no bisection was needed) to pull the complaint
baseline's Zoho side for every UTC day that needed a fresh/full pull (7, 8, 9, 10 Dec).

Work done this run:
- Incremental ClickHouse return-request pull for the complaint baseline: 4 chunks (12/19/26 Nov, 3 Dec
  windows) saved to `cmp_returns_*.json`, closing the "returns pull covers through yesterday" gate (now
  2026-08-26..2026-12-10, no gaps).
- Closed all core + EOD Warehouse-verdict gaps via the MCP fallback: 35 core tickets past T-2 + 7
  provisional re-reads (42 tickets, full-thread read every time) - 2 genuine admissions (273225/5049212
  "We have sent short qty to CX", 273181/4930605 "We have sent short qty to CX"), rest denied / no_wh_comment
  / unrecognized (one "Footage not found" each for 273185, 273274). Rebuilt `build_full_dataset.py`
  (wh_accepted 203->205, `reconciles: true`), `build_report.py`.
- `build_eod_auto.py` run **before** the core rebuild the first time, which left the two newly-admitted
  EOD tickets' picker/qc fields null (data.json hadn't picked up the new core chunk yet) - caught in the
  step-8 sanity pass, fixed by re-running `build_eod_auto.py` **after** `build_full_dataset.py` (correct
  order per the pipeline doc). EOD now 2026-12-08, 34 tickets, 2 accepted, full picker/packer/qc/manifester
  chain for both (pulled packer/manifester via ClickHouse `marketplace_order_status_log` status 52/64;
  picker/qc came from data.json). Location sanity-checked: Bangalore picker `_BLRWH` / Patna picker `_PAT`
  match the ClickHouse-joined warehouse name for both accepted orders.
- Full Zoho ticket pull (all dispositions) for the complaint baseline, UTC days 7-10 Dec via the MCP
  fallback (3-hour windows, exact row counts matched the single-query day totals: 177 / 201 / 191 / 126
  tickets, no dedup collisions) - replaces 68/59/47/0 tickets from the previous day's partial REST-less
  pulls. Closed the 3 remaining baseline WH-verdict gaps (273201, 273333, 273243 - all `no_wh_comment`,
  no Warehouse-role comment on any of the three threads).
- Rebuilt in order: `build_complaints.py` (0 WH verdict gaps), `cmp_view_spec.py`, pulled 11 days of
  delivered-order counts (ClickHouse, re-pull window per the doc) through 2026-12-09, `build_monthly.py`,
  `archive_exports.py`, `sanity_check.py --soft`, `build_html.py`.
- Gates: **24/31 green**, 7 red - same structural causes as every recent run, unchanged (see below).
- Tests: `test_wh_comment_classifier.py` (99/99), `test_rca.py` (17/17), `test_rca_trend.py`,
  `test_wfr_expiry.py` (0 failures), `check_view_from_export.py` (0/30132 mismatches), `node test_view_js.js
  wfr|damage` (0 diffs). `test_complaints.py` (1 failure: unread damage photos - not a regression),
  `test_wfr_rca.py` (3 failures: "Inputs pending" rows - not a regression), `node test_view_js.js swap`
  (4 cell diffs, traceable to unpaired swap complaint 5032553 - not a regression) and `node
  test_monthly_js.js` (16 diffs, all on the "Dec (1-9)" column - the Google Sheet's formula raw-tab
  snapshot is not resynced from this container; that resync is a `gsheet/Code.gs` trigger on the live
  Sheet, not a pipeline step here) - same class as every recent run, not newly chased.

Gates still red, same 2 structural causes as every recent run, plus their downstream consequences:

## 1. cdn.platinumrx.in not in this environment's network allowlist (re-confirmed this run: CONNECT tunnel failed, 403)

Blocks every photo-read-dependent gate: 144 damage-tab complaint rows "Photo not read yet" (up from 127,
more complaints entered the 60-day window), the "WFR root-cause inputs pending" complaints (247, up from
226), and the 3 unpaired/unclassified swap cases that still need their invoice/label photo read to get a
return-state. An unattended run cannot approve `update_environment` live - needs the owner to add the host
once from an interactive session. (This also leaves the order-swap export and RCA root-cause export stuck
at 2026-11-28, since their remaining inputs are image reads.)

## 2. Zoho Desk REST credentials missing (`pipeline/.zoho.env`)

Still absent. The MCP fallback covered this run's full WH-verdict backlog and the complaint-baseline
ticket pull fine (see above), but does not scale to the full RCA/swap chain's REST-only scripts
(`pull_dependency.py`, `pull_ticket_routing.py`, `pull_swap_tickets.py`, `pull_swap_routing.py`) across the
full 90-day ticket window at the rate needed to catch the swap/RCA exports up from 2026-11-28 to today in
one session - these need either the REST token renewed, or a session with a larger budget set aside
specifically for the by-hand MCP recipe at that scale.

To renew REST: Self Client at https://api-console.zoho.in (org 60026539570) -> Generate Code (scopes
`Desk.tickets.READ,Desk.basic.READ,Desk.search.READ`) -> `pipeline/.zoho.env` -> `python3
pipeline/zoho_exchange_code.py <code>`.
