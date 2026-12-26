# Known blockers in this container (2026-12-26 7pm scheduled run)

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
- Pulled the 1 outstanding ClickHouse `cmp_returns_20261219_20261226.json` chunk (closed "returns pull covers
  through yesterday" - now 2026-08-26..2026-12-26, no gaps; the other 3 trailing-28-day chunks were left as-is,
  already refreshed the day before, to stay lean).
- Read live Warehouse-comment threads via the Zoho Desk MCP fallback for every ticket needing a verdict this run:
  38 core tickets past T-2 with no cached verdict (T-2 day = 2026-12-24) + 3 stale provisional re-reads (7-day
  window, all 3 unchanged - stayed `no_wh_comment`) + 5 complaint-baseline WH-verdict-gap tickets = 46 live
  full-thread reads, 0 shortcuts, paired by ticketNumber via `searchTickets`. **4 new admissions**: 275784/order
  5242358, 275723/order 5319126, 275705/order 5290918 (all "We have sent short qty to CX"), and 275782/order
  5304063 ("We have sent deferent batch number of medicine to CX" - the differs-batch admission phrase). Full
  picker/packer/qc/manifester chain pulled for the first 3 (already-cached ClickHouse core chunks had the rows,
  just needed `build_full_dataset.py` re-run; `eod_chain.json` patched by hand for packer/manifester) and
  backfilled. `wh_accepted` moved 227 -> 230 on the core dataset; complaint baseline WH accepted 203 -> 204 (one
  admission, 275782, was a complaint-baseline-only ticket outside the core 90-day ticket pull's 5 sub-dispositions).
- Caught and fixed a real bug mid-run: `ingest_wh.py` writes `order_id: null` for a ticket not present in
  `data.json` (every complaint-baseline ticket outside the core pull's sub-disposition filter) and does not fall
  back to the ticket pulled from Zoho; `sanity_check.py --soft` caught it (`1 orders without any 'admitted' ticket
  verdict ['5304063']` for a complaint row already counted accepted). Patched `order_id` by hand for the 5 tickets
  from this run's own `searchTickets`/`build_complaints.py` output, re-ran `build_complaints.py` -> clean.
- Rebuilt EOD tab for T-2=2026-12-24 (`build_eod_auto.py`) - 3 admissions, full picker/packer/qc/manifester chain.
- Re-pulled the trailing 10 days (16-25 Dec) of `ch_delivered_daily.json` (today 26 Dec never pulled, partial day)
  per the docstring's "a late cancel event can remove an order" note - closed "delivered-orders counts reach T-2".
- Rebuilt in order: `build_full_dataset.py`, `build_report.py`, `build_eod_auto.py`, `build_complaints.py` (ran
  twice - once before the order_id fix, once after), `build_macro_trend.py`, `cmp_view_spec.py`, `build_monthly.py`,
  `archive_exports.py` (run twice around `build_monthly.py`, same as recent runs), `sanity_check.py --soft`,
  `build_html.py`.
- Tests: `test_wh_comment_classifier.py` 99/99, `test_complaints.py` 1 expected failure (photo backlog, see
  below), `node test_view_js.js wfr damage swap` all cells match (0 diffs), `node test_monthly_js.js` 138 checks 0
  differences.
- Gates: **18/25 green**, same level as recent runs - the 7 still red are the same 2 structural causes below plus
  their direct downstream consequences, unchanged in nature from recent runs. `sanity_check.py --soft`: 22 pass,
  5 fail (all tied to the same 2 structural causes).

Gates still red, same 2 structural causes, plus their downstream consequences (unchanged from recent runs):

## 1. cdn.platinumrx.in not in this environment's network allowlist

Confirmed still blocked this run (`curl` to the host returns `connect_rejected, HTTP 403` from the agent proxy).
Blocks every photo-read-dependent gate: 329 damage-tab complaint rows "Photo not read yet" (up from 316), the "WFR
root-cause inputs pending" complaints (584, up from 579), and 12 unpaired/unclassified swap cases that still need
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

Still absent. The MCP fallback covered this run's core ticket pull (returns-only, no new ticket-pull day was
needed) and WH-verdict reads (38 past-T-2 + 3 provisional + 5 baseline-gap) fine, but does not scale to the full
RCA/swap chain's REST-only scripts across the full 90-day ticket window.

To renew REST: Self Client at https://api-console.zoho.in (logged in as a user inside org 60026539570) -> Generate
Code (scopes `Desk.tickets.READ,Desk.basic.READ,Desk.search.READ`) -> put `ZOHO_CLIENT_ID/SECRET` in the gitignored
`pipeline/.zoho.env` -> `python3 pipeline/zoho_exchange_code.py <code>`.

## sanity_check.py (5 failing checks, cap 2026-12-24)

All 5 are the swap/RCA-export-staleness and damage-photo-backlog checks (`[3 swap]`, `[4 damage]`, `[5 fresh]`
sections) - direct consequences of blockers #1/#2 above, not new issues. The other 22 sanity sections pass,
including WH-accepted reconciliation across the verdict cache / EOD history / complaint baseline / macro table.
One WARN carried over (not a FAIL, informational, unchanged from recent runs): 4 admitted dashboard tickets
(266256, 266260, 266262, 266328) whose order is not WH-accepted in the complaint baseline (no return request yet /
multi-order ticket / complaint type differs) - flagged per the sanity script's own output, not investigated
further this run (budget).
