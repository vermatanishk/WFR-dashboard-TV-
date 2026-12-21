# Known blockers in this container (2026-12-21 7pm scheduled run)

## This run: 18/25 gates green (7 red) - same 2 structural causes as every recent run

Both connectors worked this run (ClickHouse org PlatinumRx, service PRx Nucleus; Zoho org 60026539570 via MCP).
`pipeline/.zoho.env` is still absent, so REST-only scripts (`pull_complaint_tickets.py`, `recheck_wh_comments.py`,
`pull_dependency.py`, `pull_ticket_routing.py`, `pull_swap_tickets.py`, `pull_swap_routing.py`, `read_swap_wh.py`,
`scan_pack_text.py`, `scan_expiry_text.py`) cannot run; the core/EOD/complaint-baseline layers were refreshed by
hand with the Zoho Desk MCP fallback (searchTickets by ticketNumber -> internal id -> getTicketComments, full-thread
read every time, classified per `wh_comment_classifier.classify_wh_comments()`'s rules, paired by ticketNumber never
by position - each getTicketComments call is already scoped to one internal ticket id, so there is no batch-ordering
risk there) and the ClickHouse MCP (results saved straight to files, kept out of context per the lean-budget mandate).

Work done this run:
- Pulled the 4 ClickHouse `cmp_returns_*` chunks (23 Nov - 21 Dec) per `refresh_all.py plan` - closed "returns pull
  covers through yesterday" (now 2026-08-26..2026-12-21, no gaps).
- Read live Warehouse-comment threads for all 43 tickets needing a core-dataset verdict (32 past T-2 with no cached
  verdict + 11 provisional re-reads due in the last 7 days), via two parallel forked sub-sessions each reading ~21
  tickets' full comment threads through the Zoho MCP and writing a compact ticketNumber -> Warehouse-comment-only
  JSON, merged and run through the real classifier (`ingest_wh.py`, never a hand verdict) - **2 new admissions**:
  275049/order 5221855 ("Paker didn't removed the medicine outside properly") and 275044/order 5234652 ("We have
  sent short qty to CX Only one qty short"). `wh_accepted` 217 -> 221 (core dataset).
- Pulled 2026-12-20's Zoho tickets (Return-and-Pickup disposition, 22 tickets, one MCP searchTickets call - the
  whole day fit under the 100-ticket page limit) -> `ingest_tickets.py` -> `extend_consolidated.py` (7 new orders
  needing ClickHouse joins) -> 4 ClickHouse pulls (returns/pickers/QC/cold) -> `add_core_chunk.py 26`.
- Closed the 2 complaint-baseline WH-verdict gaps surfaced by `build_complaints.py` (tickets 275021 MRP/batch -
  "unrecognized", 275020 Damage - "no_wh_comment") via the same MCP read + `ingest_wh.py` path.
- Rebuilt EOD tab for T-2=2026-12-19 (`build_eod_auto.py`): 2 admissions; pulled packer/manifester (status 52/64)
  for the 2 orders it flagged as missing from `eod_chain.json` and reran - clean.
- Rebuilt in order: `build_full_dataset.py`, `build_report.py`, `build_complaints.py` (0 WH-verdict gaps),
  `cmp_view_spec.py`, `build_macro_trend.py`, pulled the trailing delivered-order days (11-21 Dec, late-event
  re-pull) into `ch_delivered_daily.json`, `build_monthly.py`, `build_swap.py` (closed "swap complaints all covered
  by a case": the 2 ticketless baseline swap complaints auto-attached to cases), `swap_view_spec.py`,
  `archive_exports.py`, `build_html.py`.
- Tests: `test_wh_comment_classifier.py` 99/99, `test_complaints.py` 1 expected failure (photo backlog, see
  below), `node test_view_js.js wfr damage swap` all cells match (caught and fixed a self-introduced mismatch:
  running `build_swap.py` without following with `swap_view_spec.py` left `swap_trend.json` stale against the
  refreshed `swap_export.json` - re-ran `swap_view_spec.py` + `build_html.py`, clean on retest).
- Gates: **18/25 green** (up from 17/25 on 2026-12-20; the 7 still red are the same 2 structural causes below plus
  their direct downstream consequences, unchanged in nature from recent runs).

Gates still red, same 2 structural causes, plus their downstream consequences (unchanged from recent runs):

## 1. cdn.platinumrx.in not in this environment's network allowlist

Confirmed still blocked this run (`curl` to the host returns `connect_rejected, HTTP 403` from the agent proxy).
Blocks every photo-read-dependent gate: 287 damage-tab complaint rows "Photo not read yet" (up from 281, new
complaints added faster than the backlog can be cleared without photo access), the "WFR root-cause inputs pending"
complaints (486, up from 475), and 11 unpaired/unclassified swap cases that still need their invoice/label photo
read to get a return-state. An unattended run cannot approve `update_environment` live - needs the owner to add
the host once from an interactive session. This also leaves the order-swap export and RCA root-cause export stuck
at 2026-11-28, since their remaining inputs are image reads plus REST-scale pulls.

Scoping decision this run (lean-budget mandate, repeated from every run since 2026-11-28): the RCA export, swap
export, and the growing WFR root-cause-inputs backlog were deliberately NOT attempted at full scale - they need
REST at volume (pull_swap_tickets.py / pull_swap_routing.py / read_swap_wh.py, pull_dependency.py etc. all REST-
only, no MCP-fallback recipe exists for the swap/RCA chains the way it does for core tickets and WH verdicts) and/
or photo reads that are network-blocked anyway. They need either REST restored at volume or a dedicated,
larger-budget session once the network allowlist is fixed.

## 2. Zoho Desk REST credentials missing (`pipeline/.zoho.env`)

Still absent. The MCP fallback covered this run's core (32 past T-2 + 11 provisional re-reads + 2 complaint-
baseline gap tickets = 45 tickets) WH-verdict gaps fine, plus one day's new ticket pull (22 tickets, single-call),
but does not scale to the full RCA/swap chain's REST-only scripts across the full 90-day ticket window.

To renew REST: Self Client at https://api-console.zoho.in (logged in as a user inside org 60026539570) -> Generate
Code (scopes `Desk.tickets.READ,Desk.basic.READ,Desk.search.READ`) -> put `ZOHO_CLIENT_ID/SECRET` in the gitignored
`pipeline/.zoho.env` -> `python3 pipeline/zoho_exchange_code.py <code>`.

## sanity_check.py (5 failing checks, cap 2026-12-19)

All 5 are the swap/RCA-export-staleness and damage-photo-backlog checks (`[3 swap]`, `[4 damage]`, `[5 fresh]`
sections) - direct consequences of blockers #1/#2 above, not new issues. The other 23 sanity sections pass,
including WH-accepted reconciliation across the verdict cache / EOD history / complaint baseline / macro table.
