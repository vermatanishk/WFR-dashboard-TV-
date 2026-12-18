# Known blockers in this container (2026-12-18 7pm scheduled run)

## This run: 18/25 gates green (7 red) - same 2 structural causes as every recent run

Both connectors worked (ClickHouse org PlatinumRx, service PRx Nucleus; Zoho org 60026539570 via MCP).
`pipeline/.zoho.env` is still absent, so REST-only scripts (`pull_complaint_tickets.py`, `recheck_wh_comments.py`,
`pull_dependency.py`, `pull_ticket_routing.py`, `pull_swap_tickets.py`, `pull_swap_routing.py`, `read_swap_wh.py`,
`scan_pack_text.py`, `scan_expiry_text.py`) cannot run; the core/EOD/complaint-baseline layers were refreshed by
hand with the Zoho Desk MCP fallback (searchTickets by ticketNumber -> internal id -> getTicketComments, full-thread
read every time, classified with `wh_comment_classifier.classify_wh_comments()` via `ingest_wh.py`, paired by
ticketNumber never by position) and the ClickHouse MCP (results saved straight to files with `save_ch_result.py`
or written inline when small, kept out of context per the lean-budget mandate).

Work done this run:
- Pulled the 4 trailing ClickHouse `cmp_returns_*` chunks (20 Nov - 18 Dec), closing "returns pull covers through
  yesterday" (now 2026-08-26..2026-12-18, no gaps).
- Closed the "provisional verdicts re-read (last 7 days)" gate: 21 stale `no_wh_comment`/`unrecognized` tickets
  re-read live via the Zoho MCP - 1 new denial (274324), 2 unrecognized (footage-not-available notes), 18
  confirmed no admission.
- Re-pulled 5 Zoho complaint-ticket days (12, 13, 15, 16, 17 Dec - either never pulled or pulled <2 days after
  they ended) via the MCP day-window recipe (`cf_dispositions:Return and Pickup`, hourly/day windows, no `from`
  offset), closing the "zoho complaint tickets" gate.
- `extend_consolidated.py` picked up 47 new WFR-category tickets from those days; pulled ClickHouse core chunk
  c24 (44 orders: returns/pickers/QC + cold flags) and ran `add_core_chunk.py`.
- Closed the core "WH verdicts read (tickets past T-2)" gate: 13 newly-surfaced tickets of T-2=2026-12-16 read
  live via the Zoho MCP - **1 new admission** (274536, order 5138646, "we have sent short qty"), 6 denials, 1
  unrecognized (batch-disclaim note), 5 no_wh_comment. `wh_accepted` 215 -> 216.
- Closed the complaint-baseline WH-verdict gap: 5 more tickets read the same way (2 denials, 3 no_wh_comment).
  `build_complaints.py` verdict gaps now 0.
- Rebuilt EOD tab for T-2=2026-12-16 (`build_eod_auto.py`): 1 admission (order 5138646); pulled its
  packer/manifester (status 52/64) into `eod_chain.json` to complete the chain.
- Rebuilt in order: `build_full_dataset.py`, `build_report.py`, `build_complaints.py`, `cmp_view_spec.py`,
  `build_macro_trend.py`, `build_monthly.py`, `archive_exports.py`, `build_html.py`.
- Tests: `test_wh_comment_classifier.py` 99/99, `test_complaints.py` 1 expected failure (photo backlog, see
  below), `node test_view_js.js wfr damage swap` all cells match.
- Gates: **18/25 green** (was 18/25 on 2026-12-17, same split - new tickets fully absorbed this run).

Gates still red, same 2 structural causes, plus their downstream consequences (unchanged from recent runs):

## 1. cdn.platinumrx.in not in this environment's network allowlist

Confirmed still blocked this run (`curl` to the host returns `connect_rejected, HTTP 403` from the agent proxy).
Blocks every photo-read-dependent gate: 258 damage-tab complaint rows "Photo not read yet" (up from 243), the
"WFR root-cause inputs pending" complaints (426, up from 399), and 9 unpaired/unclassified swap cases that still
need their invoice/label photo read to get a return-state. An unattended run cannot approve `update_environment`
live - needs the owner to add the host once from an interactive session. This also leaves the order-swap export
and RCA root-cause export stuck at 2026-11-28, since their remaining inputs are image reads plus REST-scale pulls.

Scoping decision this run (lean-budget mandate, repeated from every run since 2026-11-28): the RCA export, swap
export, and the growing WFR root-cause-inputs backlog were deliberately NOT attempted at full scale - they need
REST at volume (pull_swap_tickets.py / pull_swap_routing.py / read_swap_wh.py, pull_dependency.py etc. all REST-
only, no MCP-fallback recipe exists for the swap/RCA chains the way it does for core tickets and WH verdicts) and/
or photo reads that are network-blocked anyway. They need either REST restored at volume or a dedicated,
larger-budget session once the network allowlist is fixed.

## 2. Zoho Desk REST credentials missing (`pipeline/.zoho.env`)

Still absent. The MCP fallback covered this run's core (13 tickets), provisional re-read (21 tickets), and
complaint-baseline (5 tickets) WH-verdict gaps fine, but does not scale to the full RCA/swap chain's REST-only
scripts across the full 90-day ticket window.

To renew REST: Self Client at https://api-console.zoho.in (org 60026539570) -> Generate Code (scopes
`Desk.tickets.READ,Desk.basic.READ,Desk.search.READ`) -> `pipeline/.zoho.env` -> `python3
pipeline/zoho_exchange_code.py <code>`.
