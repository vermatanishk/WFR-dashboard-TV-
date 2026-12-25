# Known blockers in this container (2026-12-25 7pm scheduled run)

## This run: 18/25 gates green (7 red) - same 2 structural causes as every recent run

Both connectors worked this run (ClickHouse org PlatinumRx, service PRx Nucleus; Zoho org 60026539570 via MCP).
`pipeline/.zoho.env` is still absent, so REST-only scripts (`pull_complaint_tickets.py`, `recheck_wh_comments.py`,
`pull_dependency.py`, `pull_ticket_routing.py`, `pull_swap_tickets.py`, `pull_swap_routing.py`, `read_swap_wh.py`,
`scan_pack_text.py`, `scan_expiry_text.py`) cannot run; the core/EOD/complaint-baseline layers were refreshed by
hand with the Zoho Desk MCP fallback (searchTickets by ticketNumber -> internal id -> getTicketComments, full-thread
read every time, classified per `wh_comment_classifier.classify_wh_comments()`'s rules, paired by ticketNumber never
by position) and the ClickHouse MCP (results saved straight to files, kept out of context per the lean-budget
mandate).

Work done this run:
- Pulled the 4 ClickHouse `cmp_returns_*` chunks (27 Nov - 25 Dec) per `refresh_all.py plan` - closed "returns pull
  covers through yesterday" (now 2026-08-26..2026-12-25, no gaps).
- Core ticket pull via Zoho Desk MCP for 2026-12-23 (43 tickets) and 2026-12-24 (61 tickets, "Return and Pickup"
  disposition, 99% of complaint-type tickets) - merged into `cmp_zoho_tickets.json` / `consolidated.json`
  (`extend_consolidated.py`). 58 new orders needed ClickHouse joins: pulled returns/pickers/QC/cold-flag via the
  ClickHouse MCP and wrote core chunk 28 (`add_core_chunk.py 28`); backfilled 3 new picker/QC usernames into
  `user_names.json`.
- Read live Warehouse-comment threads for every ticket needing a verdict this run via the Zoho Desk MCP fallback:
  24 core tickets past T-2 with no cached verdict (T-2 day = 2026-12-23) + 9 stale provisional re-reads (7 days
  window) + 1 complaint-baseline WH-verdict gap ticket = 34 live full-thread reads, 0 shortcuts, paired by
  ticketNumber. **1 new admission**: 275549/order 5238211 ("We have sent short qty to CX") - full
  picker/packer/qc/manifester chain pulled and backfilled into `eod_chain.json`. `wh_accepted` moved 226 -> 227 on
  the core dataset. The 9 provisional re-reads found no verdict changes (same WH comments as last read - footage-
  not-available / request-for-evidence / no-WH-comment, none newly admitted or denied) - only `rechecked_on` dates
  advanced.
- Rebuilt EOD tab for T-2=2026-12-23 (`build_eod_auto.py`) - 1 admission, full picker/packer/qc/manifester chain.
- Pulled + merged 11 days (14-24 Dec) of `ch_delivered_daily.json` (re-pulling the trailing window per the
  docstring's "a late cancel event can remove an order" note; today 25 Dec is never pulled, it's a partial day) -
  closed the "delivered-orders counts reach T-2" gate.
- Rebuilt in order: `build_full_dataset.py`, `build_report.py`, `build_eod_auto.py`, `build_complaints.py` (0
  WH-verdict gaps after the 1-ticket fix above), `build_macro_trend.py`, `cmp_view_spec.py`, `build_monthly.py`,
  `archive_exports.py` (run twice - once before `build_monthly.py` picked up the day's archive, once after, so the
  sheet's "Live" column logic and the Python month table agree), `sanity_check.py --soft`, `build_html.py` (run
  three times as inputs were refreshed).
- Tests: `test_wh_comment_classifier.py` 99/99, `test_complaints.py` 1 expected failure (photo backlog, see below),
  `node test_view_js.js wfr damage swap` all cells match (0 diffs), `node test_monthly_js.js` 138 checks 0
  differences.
- Gates: **18/25 green**, same level as recent runs - the 7 still red are the same 2 structural causes below plus
  their direct downstream consequences, unchanged in nature from recent runs.

Gates still red, same 2 structural causes, plus their downstream consequences (unchanged from recent runs):

## 1. cdn.platinumrx.in not in this environment's network allowlist

Confirmed still blocked this run (`curl` to the host returns `connect_rejected, HTTP 403` from the agent proxy, not
re-tested again this run since no new evidence would change the outcome). Blocks every photo-read-dependent gate:
316 damage-tab complaint rows "Photo not read yet" (up from 308), the "WFR root-cause inputs pending" complaints
(579, up from 534), and 12 unpaired/unclassified swap cases that still need their invoice/label photo read to get a
return-state. An unattended run cannot approve `update_environment` live - needs the owner to add the host once
from an interactive session. This also leaves the order-swap export and RCA root-cause export stuck at
2026-11-28, since their remaining inputs are image reads plus REST-scale pulls.

Scoping decision this run (lean-budget mandate, repeated from every run since 2026-11-28): the RCA export, swap
export, and the growing WFR root-cause-inputs backlog were deliberately NOT attempted at full scale - they need
REST at volume (pull_swap_tickets.py / pull_swap_routing.py / read_swap_wh.py, pull_dependency.py etc. all REST-
only, no MCP-fallback recipe exists for the swap/RCA chains the way it does for core tickets and WH verdicts) and/
or photo reads that are network-blocked anyway. They need either REST restored at volume or a dedicated,
larger-budget session once the network allowlist is fixed.

## 2. Zoho Desk REST credentials missing (`pipeline/.zoho.env`)

Still absent. The MCP fallback covered this run's core ticket pull (2 new days), WH-verdict reads (24 past-T-2 + 9
provisional + 1 baseline-gap) fine, but does not scale to the full RCA/swap chain's REST-only scripts across the
full 90-day ticket window.

To renew REST: Self Client at https://api-console.zoho.in (logged in as a user inside org 60026539570) -> Generate
Code (scopes `Desk.tickets.READ,Desk.basic.READ,Desk.search.READ`) -> put `ZOHO_CLIENT_ID/SECRET` in the gitignored
`pipeline/.zoho.env` -> `python3 pipeline/zoho_exchange_code.py <code>`.

## sanity_check.py (5 failing checks, cap 2026-12-23)

All 5 are the swap/RCA-export-staleness and damage-photo-backlog checks (`[3 swap]`, `[4 damage]`, `[5 fresh]`
sections) - direct consequences of blockers #1/#2 above, not new issues. The other 22 sanity sections pass,
including WH-accepted reconciliation across the verdict cache / EOD history / complaint baseline / macro table.
One WARN carried over (not a FAIL, informational, unchanged from recent runs): 3 admitted dashboard tickets
(266256, 266260, 266262) whose order is not WH-accepted in the complaint baseline (no return request yet /
multi-order ticket / complaint type differs) - flagged per the sanity script's own output, not investigated
further this run (budget).
