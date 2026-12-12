# Known blockers in this container (2026-12-12 7pm scheduled run)

## This run: 17/25 gates green (8 red) - ClickHouse + Zoho Desk MCP connectors both worked, REST still absent

Both connectors worked (ClickHouse org PlatinumRx, service PRx Nucleus; Zoho org 60026539570 via MCP).
`pipeline/.zoho.env` is still absent in this container, so every REST-only script fails immediately.
Used the Zoho Desk MCP fallback (searchTickets by ticketNumber -> internal id -> getTicketComments,
full-thread read every time, paired by ticketNumber not position) for the core ticket pull and
Warehouse-verdict backlog, and the ClickHouse MCP (chunked results auto-saved to a file, copied straight
into `zoho_raw90/` - no large payloads read into the session) for the complaint baseline's return-request
pulls and the new orders' core joins.

Work done this run:
- Noticed the prior run's `data.json` ticket pull had stalled at 2026-12-09 (Dec 10-11 tickets never
  pulled), which was silently passing the "core data.json" gate (it only checks `generated_at`, not
  actual ticket coverage) while leaving 2 full days of tickets invisible to Tab 1/EOD. Pulled Dec 10
  (31 tickets) and Dec 11 (29 tickets) via the Zoho Desk MCP across the 5 mis-shipment sub-dispositions
  (`cf_sub_disposition`, day-level `createdTimeRange`, well under the 100-row page limit so the
  2026-11-26 offset-paging bug never triggered), merged into `cmp_zoho_tickets.json` /
  `consolidated.json`, and pulled the 58 new orders' ClickHouse joins (returns/pickers/qc/cold flag,
  chunk c21) + the 60/64 packer/manifester pair for the 2 newly-admitted EOD orders.
- Closed all core + EOD Warehouse-verdict gaps via the MCP fallback: 13 provisional re-reads (0 verdict
  changes, all confirmed `no_wh_comment`/`unrecognized`) + 29 new Dec-10 tickets (2 genuine admissions -
  273637/order 5131856 and 273648/order 5116059, both "we have sent wrong sku to CX"; 26 denials, 1
  `no_wh_comment`). `wh_accepted` moved 205 -> 207, `reconciles` holds.
- ClickHouse: 4 complaint-baseline return-request chunks (14/21/28 Nov, 5 Dec windows) saved to
  `cmp_returns_*.json`, closing the "returns pull covers through yesterday" gate (now
  2026-08-26..2026-12-12, no gaps). **Caught and fixed a column-aliasing bug in this run's own query**
  (`SELECT x.order_id` without `AS order_id` made ClickHouse name the column literally `x.order_id`,
  which crashed `build_complaints.py`'s `load_returns()` with `KeyError: 'order_id'` on first run -
  fixed by renaming the key in all 4 saved files before re-running).
- Rebuilt in order: `build_full_dataset.py`, `build_report.py`, `build_eod_auto.py` (for_date
  2026-12-10, 27 tickets, 2 accepted - full picker/packer/qc/manifester chain filled), `build_macro_trend.py`,
  `build_complaints.py` (0 WH verdict gaps), `cmp_view_spec.py`, `build_monthly.py`, `archive_exports.py`,
  `sanity_check.py --soft`, `build_html.py`.
- Gates: **17/25 green**, 8 red. Tests: `test_wh_comment_classifier.py` (99/99), `test_complaints.py`
  (1 failure: unread damage photos - not a regression, see below), `check_view_from_export.py`
  (0/30132 mismatches), `node test_view_js.js wfr|damage` (0 diffs both).

Gates still red, same 2 structural causes as every recent run, plus their downstream consequences:

## 1. cdn.platinumrx.in not in this environment's network allowlist (re-confirmed this run: CONNECT tunnel failed, 403)

Blocks every photo-read-dependent gate: 174 damage-tab complaint rows "Photo not read yet" (up from 157
as more days entered the 60-day window), the "WFR root-cause inputs pending" complaints (296, up from
269), and the 3 unpaired/unclassified swap cases that still need their invoice/label photo read to get a
return-state. An unattended run cannot approve `update_environment` live - needs the owner to add the
host once from an interactive session. (This also leaves the order-swap export and RCA root-cause export
stuck at 2026-11-28, since their remaining inputs are image reads.)

## 2. Zoho Desk REST credentials missing (`pipeline/.zoho.env`)

Still absent. The MCP fallback covered this run's full ticket-pull + WH-verdict backlog (31+29 new
tickets, 13 provisional re-reads) fine, but does not scale to the full RCA/swap chain's REST-only
scripts (`pull_dependency.py`, `pull_ticket_routing.py`, `pull_swap_tickets.py`, `pull_swap_routing.py`)
across the full 90-day ticket window at the rate needed to catch the swap/RCA exports up from
2026-11-28 to today in one session, nor the 3 residual "swap complaint without a case" gaps (new this
run: 4996883, 5041089, 5087749) - those need either the REST token renewed, or a session with a larger
budget set aside specifically for the by-hand MCP recipe at that scale.

To renew REST: Self Client at https://api-console.zoho.in (org 60026539570) -> Generate Code (scopes
`Desk.tickets.READ,Desk.basic.READ,Desk.search.READ`) -> `pipeline/.zoho.env` -> `python3
pipeline/zoho_exchange_code.py <code>`.
