# Known blockers in this container (2026-12-09 7pm scheduled run)

## This run: 24/31 gates green (7 red) - ClickHouse + Zoho Desk MCP connectors only, REST still down

Both connectors worked (ClickHouse org PlatinumRx, Zoho org 60026539570 via MCP). `pipeline/.zoho.env` is
still absent in this container, so every REST-only script fails immediately. Used the Zoho Desk MCP
fallback (searchTickets by ticketNumber -> internal id -> getTicketComments, full-thread read every time,
paired by ticketNumber not position) for every ticket that needed a fresh Warehouse-comment verdict.

Work done this run:
- Incremental ClickHouse return-request pull for the complaint baseline: 4 chunks (11/18/25 Nov, 2 Dec
  windows) saved to `cmp_returns_*.json`, closing the "returns pull covers through yesterday" gate (now
  2026-08-26..2026-12-09, no gaps). **Found and fixed a query bug**: `SELECT x.*, mo.warehouse_id wh, ...`
  qualifies the expanded column as `x.order_id`, not `order_id` - all 4 new files had this and crashed
  `build_complaints.load_returns()` with `KeyError: 'order_id'` until renamed.
- Closed all core + EOD + baseline Warehouse-verdict gaps via the MCP fallback: 15 core provisional
  re-reads (2 new denials: 272808/273808->proper-medicine, 273723/5059419; 1 new unrecognized: 272824
  "Footage not found because it's too old order"; 12 confirmed unchanged no_wh_comment - no new genuine
  admissions in that batch) + 38 EOD T-2 (2026-12-07) tickets, full fresh comment read per the EOD tab's
  own no-caching rule (34 denied, 2 no_wh_comment, 1 unrecognized, **1 genuine admission**: ticket
  273059/order 5083127, Hyderabad WH, "We have sent short qty to CX" - full picker/packer/qc/manifester
  chain pulled and written to `eod_chain.json`) + 1 core-gate ticket (272998, no Warehouse comment) + 2
  complaint-baseline gap tickets (272993 denied, 273032 no_wh_comment).
- Core dataset extended: `extend_consolidated.py` picked up 106 newly-pulled Dec 7-9 tickets (5
  sub-dispositions) from the MCP day-pulls (`ingest_tickets.py` per day); pulled a new core chunk (c20, 92
  orders: returns/pickers/qc/cold via 4 direct ClickHouse MCP queries, written through `add_core_chunk.py
  20`) so the new tickets' resolution isn't a false `no_return_record`.
- Rebuilt in order: `build_full_dataset.py` (wh_accepted 202->203, `reconciles: true`), `build_report.py`,
  `build_eod_auto.py` (EOD advanced 2026-12-06 -> 2026-12-07), `build_macro_trend.py`, `build_complaints.py`
  (0 WH verdict gaps), `build_monthly.py`, `cmp_view_spec.py`, pulled 11 more days of delivered-order counts
  (`ch_delivered_daily.json` now through 2026-12-08) to close the month-table gate, `archive_exports.py`,
  `sanity_check.py --soft`, `build_html.py`.
- Gates: **24/31 green**, 7 red - the same 2 structural causes as every recent run, unchanged (see below).
- Tests: `test_wh_comment_classifier.py` (99/99), `test_rca.py` (17/17), `test_rca_trend.py`,
  `test_wfr_expiry.py` (0 failures), `check_view_from_export.py` (0/30132 mismatches), `node test_view_js.js
  wfr|damage` (0 diffs), `node test_gsheet_upsert.js` (9/9 pass). `test_complaints.py` (1 failure: unread
  damage photos, 99 - not a regression), `test_wfr_rca.py` (3 failures: "Inputs pending" rows, not a
  regression) - same class as every recent run. **Not newly chased, same minor findings as last run**:
  `node test_view_js.js swap` (4 cell diffs, traceable to unpaired swap complaint 5032553) and `node
  test_monthly_js.js` (16 diffs, all on the "Dec (1-8)" column - the Google Sheet's formula raw-tab
  snapshot is not resynced from this container; that resync is a `gsheet/Code.gs` trigger on the live
  Sheet, not a pipeline step here).
- **Flagging for human review** (not auto-resolved, per sanity_check.py WARN): 3 admitted Warehouse verdicts
  on dashboard tickets (263424, 263432, 263456) whose order currently shows as NOT WH-accepted in the
  complaint baseline (no return request yet / multi-order ticket / complaint type differs) - same class of
  known lag documented in CLAUDE.md ("a confirmed WH admission can still show 0 on Tab 1 if ClickHouse has
  no return row yet"), not a classifier bug.

Gates still red, same 2 structural causes as every recent run, plus their downstream consequences:

## 1. cdn.platinumrx.in not in this environment's network allowlist (re-confirmed this run: CONNECT tunnel failed, 403)

Blocks every photo-read-dependent gate: 127 damage-tab complaint rows "Photo not read yet" (up from 114,
more complaints entered the 60-day window), the "WFR root-cause inputs pending" complaints (226, up from
199), and the 3 unpaired/unclassified swap cases that still need their invoice/label photo read to get a
return-state. An unattended run cannot approve `update_environment` live - needs the owner to add the host
once from an interactive session. (This also leaves the order-swap export and RCA root-cause export stuck
at 2026-11-28, since their remaining inputs are image reads.)

## 2. Zoho Desk REST credentials missing (`pipeline/.zoho.env`)

Still absent. The MCP fallback covered this run's full WH-verdict backlog fine (15 core provisional + 38
EOD + 1 core-gate + 2 baseline tickets = 56 tickets read live, one genuine new admission found) and the
Zoho ticket pull for the complaint baseline (3 days, 174 tickets, via `searchTickets` + `ingest_tickets.py`),
but does not scale to the full RCA/swap chain's REST-only scripts (`pull_dependency.py`,
`pull_ticket_routing.py`, `pull_swap_tickets.py`, `pull_swap_routing.py`) - these need an interactive
session to run the MCP-by-hand recipe at the scale the RCA/swap chain needs, or the REST token renewed
(self-client re-auth steps are in CLAUDE.md's 2026-11-22 section).

To renew REST: Self Client at https://api-console.zoho.in (org 60026539570) -> Generate Code (scopes
`Desk.tickets.READ,Desk.basic.READ,Desk.search.READ`) -> `pipeline/.zoho.env` -> `python3
pipeline/zoho_exchange_code.py <code>`.
