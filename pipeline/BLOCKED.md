# Known blockers in this container (2026-12-23 7pm scheduled run)

## This run: 18/25 gates green (7 red) - same 2 structural causes as every recent run

Both connectors worked this run (ClickHouse org PlatinumRx, service PRx Nucleus; Zoho org 60026539570 via MCP).
`pipeline/.zoho.env` is still absent, so REST-only scripts (`pull_complaint_tickets.py`, `recheck_wh_comments.py`,
`pull_dependency.py`, `pull_ticket_routing.py`, `pull_swap_tickets.py`, `pull_swap_routing.py`, `read_swap_wh.py`,
`scan_pack_text.py`, `scan_expiry_text.py`) cannot run; the core/EOD/complaint-baseline layers were refreshed by
hand with the Zoho Desk MCP fallback (searchTickets by ticketNumber -> internal id -> getTicketComments, full-thread
read every time, classified per `wh_comment_classifier.classify_wh_comments()`'s rules via `ingest_wh.py`, paired by
ticketNumber never by position) and the ClickHouse MCP (results saved straight to files, kept out of context per the
lean-budget mandate).

Work done this run:
- Pulled the 4 ClickHouse `cmp_returns_*` chunks (25 Nov - 23 Dec) per `refresh_all.py plan` - closed "returns pull
  covers through yesterday" (now 2026-08-26..2026-12-23, no gaps).
- Pulled 2 days of core-dataset tickets (Dec 21, Dec 22; 44 + 45 Return-and-Pickup tickets via `searchTickets`
  customField1="cf_dispositions:Return and Pickup") through the MCP fallback, `ingest_tickets.py` + `extend_consolidated.py`
  (50 new WFR-category tickets, 49 new orders) + a new core chunk `c27` (returns/pickers/qc/cold flag, 4 ClickHouse
  pulls saved straight to scratch files then `add_core_chunk.py 27`) - closed "zoho complaint tickets" (now pulled
  2026-12-23) and brought data.json's latest ticket from 2026-12-20 up to 2026-12-22.
- Read live Warehouse-comment threads for all tickets needing a verdict this run: 11 provisional re-reads for the
  core dataset (0 new admissions), 22 fresh verdicts for the new Dec-21 EOD tickets (**1 new admission**: ticket
  275275 / order 5252411, "We have sent short qty to CX" - full packer/manifester chain backfilled into
  `eod_chain.json`), and 2 complaint-baseline WH-verdict gap tickets (both `no_wh_comment`) - `wh_accepted` moved
  221 -> 222. 0 tickets past T-2 with no verdict; 0 provisional verdicts stale.
- Rebuilt EOD tab for T-2=2026-12-21 (`build_eod_auto.py`): 1 admission, full picker/packer/qc/manifester chain.
- Pulled + merged 10 days (13-22 Dec) of `ch_delivered_daily.json` (re-pulling the trailing window per the
  docstring's "a late cancel event can remove an order" note) - closed the "delivered-orders counts reach T-2" gate.
- Rebuilt in order: `build_full_dataset.py`, `build_report.py`, `build_complaints.py` (0 WH-verdict gaps),
  `build_macro_trend.py`, `archive_exports.py`, `build_monthly.py` (re-run AFTER `archive_exports.py`, per the
  ordering note from the 2026-12-22 run - December's complaint/accepted counts moved 671->698 / 28->29 once the
  archive was current before the month table read it), `cmp_view_spec.py`, `archive_exports.py` again (to pick up
  the refreshed `delivered_daily_export.json`), `sanity_check.py --soft`, `build_html.py`.
- Tests: `test_wh_comment_classifier.py` 99/99, `test_complaints.py` 1 expected failure (photo backlog, see below),
  `node test_view_js.js wfr damage swap` all cells match (0 diffs, 3 separate invocations - passing multiple names
  in one call only ran the first), `node test_monthly_js.js` 138 checks 0 differences.
- Gates: **18/25 green**, same level as recent runs - the 7 still red are the same 2 structural causes below plus
  their direct downstream consequences, unchanged in nature from recent runs.

Gates still red, same 2 structural causes, plus their downstream consequences (unchanged from recent runs):

## 1. cdn.platinumrx.in not in this environment's network allowlist

Confirmed still blocked this run (`curl` to the host returns `connect_rejected, HTTP 403` from the agent proxy).
Blocks every photo-read-dependent gate: 301 damage-tab complaint rows "Photo not read yet" (up from 295), the "WFR
root-cause inputs pending" complaints (515, up from 497), and 12 unpaired/unclassified swap cases that still need
their invoice/label photo read to get a return-state. An unattended run cannot approve `update_environment` live -
needs the owner to add the host once from an interactive session. This also leaves the order-swap export and RCA
root-cause export stuck at 2026-11-28, since their remaining inputs are image reads plus REST-scale pulls.

Scoping decision this run (lean-budget mandate, repeated from every run since 2026-11-28): the RCA export, swap
export, and the growing WFR root-cause-inputs backlog were deliberately NOT attempted at full scale - they need
REST at volume (pull_swap_tickets.py / pull_swap_routing.py / read_swap_wh.py, pull_dependency.py etc. all REST-
only, no MCP-fallback recipe exists for the swap/RCA chains the way it does for core tickets and WH verdicts) and/
or photo reads that are network-blocked anyway. They need either REST restored at volume or a dedicated,
larger-budget session once the network allowlist is fixed.

## 2. Zoho Desk REST credentials missing (`pipeline/.zoho.env`)

Still absent. The MCP fallback covered this run's core (11 provisional + 22 fresh EOD verdicts + 2 complaint-
baseline gap tickets) WH-verdict gaps and a 2-day core-ticket pull (89 tickets) fine, but does not scale to the
full RCA/swap chain's REST-only scripts across the full 90-day ticket window.

To renew REST: Self Client at https://api-console.zoho.in (logged in as a user inside org 60026539570) -> Generate
Code (scopes `Desk.tickets.READ,Desk.basic.READ,Desk.search.READ`) -> put `ZOHO_CLIENT_ID/SECRET` in the gitignored
`pipeline/.zoho.env` -> `python3 pipeline/zoho_exchange_code.py <code>`.

## sanity_check.py (5 failing checks, cap 2026-12-21)

All 5 are the swap/RCA-export-staleness and damage-photo-backlog checks (`[3 swap]`, `[4 damage]`, `[5 fresh]`
sections) - direct consequences of blockers #1/#2 above, not new issues. The other 22 sanity sections pass,
including WH-accepted reconciliation across the verdict cache / EOD history / complaint baseline / macro table.
