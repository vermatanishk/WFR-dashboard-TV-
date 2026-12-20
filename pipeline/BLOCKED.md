# Known blockers in this container (2026-12-20 7pm scheduled run)

## This run: 17/25 gates green (8 red) - same 2 structural causes as every recent run

**Recovery note first:** the 2026-12-19 run's commit (`c88ff7e`) had been pushed to `origin/main` by the time this
session started, but this session's local `main` ref was stale and `HEAD` was detached on that commit. Fast-forwarded
local `main` onto `origin/main` and reattached `HEAD` before doing anything else - no actual push was needed this time
(unlike 2026-12-19's run, which did have to recover an unpushed commit).

Both connectors worked this run (ClickHouse org PlatinumRx, service PRx Nucleus; Zoho org 60026539570 via MCP).
`pipeline/.zoho.env` is still absent, so REST-only scripts (`pull_complaint_tickets.py`, `recheck_wh_comments.py`,
`pull_dependency.py`, `pull_ticket_routing.py`, `pull_swap_tickets.py`, `pull_swap_routing.py`, `read_swap_wh.py`,
`scan_pack_text.py`, `scan_expiry_text.py`) cannot run; the core/EOD/complaint-baseline layers were refreshed by
hand with the Zoho Desk MCP fallback (searchTickets by ticketNumber -> internal id -> getTicketComments, full-thread
read every time, classified per `wh_comment_classifier.classify_wh_comments()`'s rules, paired by ticketNumber never
by position) and the ClickHouse MCP (results saved straight to files, kept out of context per the lean-budget mandate).

Work done this run:
- Pulled the 9 ClickHouse `cmp_returns_*` chunks (21 Oct - 20 Dec) per `refresh_all.py plan` - closed "returns pull
  covers through yesterday" (now 2026-08-26..2026-12-20, no gaps).
- Re-read the 10 provisional verdicts due for re-read (last 7 days) via the Zoho MCP - 0 changes (9 confirmed
  `no_wh_comment`, 1 confirmed `unrecognized` - all 10 threads have no genuine Warehouse admission/denial).
- Pulled Zoho tickets for 18-19 Dec (mis-shipment sub-dispositions were stale since the 2026-12-19 pull ran mid-day
  on the 19th and `data.json` had nothing past 17 Dec) via Zoho MCP `searchTickets`, hourly-safe single-day calls
  (both days under the 100-ticket page limit, no pagination risk) -> `ingest_tickets.py` -> `extend_consolidated.py`
  added 60 tickets across 57 orders to the core dataset.
- Pulled the 4 ClickHouse joins (returns/pickers/QC/cold) for those 57 orders -> `add_core_chunk.py 25`; looked up
  13 new picker/QC user ids -> `user_names.json`.
- Read live Warehouse-comment threads for all 27 tickets past T-2 (18 Dec) with no cached verdict, plus 4 more
  surfaced by `build_complaints.py`'s gap check (31 tickets total) - **4 new admissions**: 274886/order 5203915
  ("we have sent wrong sku to CX"), 274889/order 5232326 ("we have sent short qty to CX"), 274896/order 5200627
  ("we have sent mismatch batch number of medicine to CX" - MRP-mismatch admission), plus the rest denials/
  no-comment/unrecognized. `wh_accepted` 217 -> 219 (core) / 191 (complaint baseline, separate in-scope count).
- Rebuilt EOD tab for T-2=2026-12-18 (`build_eod_auto.py`): 2 admissions, full picker/packer/qc/manifester chain
  (pulled packer/manifester for the 2 newly-admitted orders into `eod_chain.json`).
- Re-pulled the last 11 days of `ch_delivered_daily.json` (9-19 Dec, late-event re-pull per `build_monthly.py`'s own
  instruction) so the month table reaches the complaint-export cap with no gap.
- Rebuilt in order: `build_full_dataset.py`, `build_report.py`, `build_complaints.py`, `cmp_view_spec.py`,
  `build_macro_trend.py`, `build_monthly.py`, `archive_exports.py`, `build_html.py`.
- Tests: `test_wh_comment_classifier.py` 99/99, `test_complaints.py` 1 expected failure (photo backlog, see
  below), `node test_view_js.js wfr damage swap` all cells match.
- Gates: **17/25 green** (same 8 red as 2026-12-19, see below - net unchanged because this run intentionally did
  not touch the RCA/swap/photo backlog, which needs the fixes below).

Gates still red, same 2 structural causes, plus their downstream consequences (unchanged from recent runs):

## 1. cdn.platinumrx.in not in this environment's network allowlist

Confirmed still blocked this run (`curl` to the host returns `connect_rejected, HTTP 403` from the agent proxy).
Blocks every photo-read-dependent gate: 281 damage-tab complaint rows "Photo not read yet" (up from 274, new
complaints added faster than the backlog can be cleared without photo access), the "WFR root-cause inputs pending"
complaints (475, up from 443), and 9 unpaired/unclassified swap cases that still need their invoice/label photo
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

Still absent. The MCP fallback covered this run's core (27 tickets past T-2 + 4 complaint-baseline gap tickets +
10 provisional re-reads = 41 tickets) WH-verdict gaps fine, but does not scale to the full RCA/swap chain's
REST-only scripts across the full 90-day ticket window.

To renew REST: Self Client at https://api-console.zoho.in (org 60026539570) -> Generate Code (scopes
`Desk.tickets.READ,Desk.basic.READ,Desk.search.READ`) -> `pipeline/.zoho.env` -> `python3
pipeline/zoho_exchange_code.py <code>`.
