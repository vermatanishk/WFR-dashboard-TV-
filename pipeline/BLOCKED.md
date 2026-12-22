# Known blockers in this container (2026-12-22 7pm scheduled run)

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
- Pulled the 4 ClickHouse `cmp_returns_*` chunks (24 Nov - 22 Dec) per `refresh_all.py plan` - closed "returns pull
  covers through yesterday" (now 2026-08-26..2026-12-22, no gaps). First attempt produced columns named `x.order_id`
  etc. (ClickHouse keeps the qualifier when a CTE-qualified column isn't re-aliased) - fixed by aliasing every
  selected column explicitly before re-running all 4 chunks; verified against `build_complaints.coverage()`.
- Read live Warehouse-comment threads for all 20 tickets needing a verdict (7 past T-2 + 10 provisional re-reads for
  the core dataset, via one `searchTickets` batch by ticketNumber + 17 `getTicketComments` calls; plus the 3
  complaint-baseline WH-verdict gap tickets surfaced after `build_complaints.py`'s first pass) - **0 new admissions**
  this run (5 denied, 11 no_wh_comment, 4 unrecognized). `wh_accepted` stayed at 221.
- Rebuilt EOD tab for T-2=2026-12-20 (`build_eod_auto.py`): 0 admissions, no packer/manifester lookups needed.
- Rebuilt in order: `build_full_dataset.py`, `build_report.py`, `build_complaints.py` (0 WH-verdict gaps after the
  3-ticket close-out), `build_macro_trend.py`, `build_monthly.py`, `cmp_view_spec.py`, `archive_exports.py`,
  `sanity_check.py --soft`, `build_html.py`.
- Tests: `test_wh_comment_classifier.py` 99/99, `test_complaints.py` 1 expected failure (photo backlog, see below),
  `node test_view_js.js wfr damage swap` all cells match, `node test_gsheet_upsert.js` 9/9. Caught and fixed a
  self-introduced mismatch: running `build_monthly.py` before `archive_exports.py` (the order `refresh_all.py`'s
  STEPS list uses) left `cmp_monthly.json` undercounting the 24 complaint rows `archive_exports.py` had just added
  to the archive for the current month - `node test_monthly_js.js` caught it (10 cell diffs on "Dec (1-21)"),
  re-ran `build_monthly.py` + `build_html.py` once archive was current, 0 diffs on retest. This ordering gap in
  `refresh_all.py`'s STEPS (month table built before the archive it reads is updated) will recur whenever new
  complaints land same-day - worth moving `build_monthly.py` after `archive_exports.py` in STEPS, not done this run
  (out of scope for a lean daily pass; flagging for the owner / next larger session).
- Gates: **18/25 green**, same level as 2026-12-21 - the 7 still red are the same 2 structural causes below plus
  their direct downstream consequences, unchanged in nature from recent runs.

Gates still red, same 2 structural causes, plus their downstream consequences (unchanged from recent runs):

## 1. cdn.platinumrx.in not in this environment's network allowlist

Confirmed still blocked this run (`curl` to the host returns `connect_rejected, HTTP 403` from the agent proxy).
Blocks every photo-read-dependent gate: 295 damage-tab complaint rows "Photo not read yet" (up from 287), the "WFR
root-cause inputs pending" complaints (497, up from 486), and 12 unpaired/unclassified swap cases that still need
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

Still absent. The MCP fallback covered this run's core (7 past T-2 + 10 provisional re-reads) and complaint-baseline
(3 gap tickets) WH-verdict gaps fine, but does not scale to the full RCA/swap chain's REST-only scripts across the
full 90-day ticket window, and no new-ticket pull was needed this run (data.json's latest ticket was already only
2 days stale, within the gate's 1-day generated_at tolerance).

To renew REST: Self Client at https://api-console.zoho.in (logged in as a user inside org 60026539570) -> Generate
Code (scopes `Desk.tickets.READ,Desk.basic.READ,Desk.search.READ`) -> put `ZOHO_CLIENT_ID/SECRET` in the gitignored
`pipeline/.zoho.env` -> `python3 pipeline/zoho_exchange_code.py <code>`.

## sanity_check.py (5 failing checks, cap 2026-12-20)

All 5 are the swap/RCA-export-staleness and damage-photo-backlog checks (`[3 swap]`, `[4 damage]`, `[5 fresh]`
sections) - direct consequences of blockers #1/#2 above, not new issues. The other 23 sanity sections pass,
including WH-accepted reconciliation across the verdict cache / EOD history / complaint baseline / macro table.
