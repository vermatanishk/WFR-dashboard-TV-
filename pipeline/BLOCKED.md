# Known blockers in this container (2026-12-17 7pm scheduled run)

## This run: 18/25 gates green (7 red) - same structural causes as every recent run

Both connectors worked (ClickHouse org PlatinumRx, service PRx Nucleus; Zoho org 60026539570 via MCP).
`pipeline/.zoho.env` is still absent, so REST-only scripts (`pull_complaint_tickets.py`, `recheck_wh_comments.py`,
`pull_dependency.py`, `pull_ticket_routing.py`, `pull_swap_tickets.py`, `pull_swap_routing.py`, `read_swap_wh.py`,
`scan_pack_text.py`, `scan_expiry_text.py`) cannot run; the core/EOD/complaint-baseline layers were refreshed by
hand with the Zoho Desk MCP fallback (searchTickets by ticketNumber -> internal id -> getTicketComments, full-thread
read every time, classified with `wh_comment_classifier.classify_wh_comments()` via `ingest_wh.py`, paired by
ticketNumber never by position) and the ClickHouse MCP (results saved straight to files with `save_ch_result.py`
or written inline when small, kept out of context per the lean-budget mandate).

Work done this run:
- Checked out detached HEAD again (commits had landed off `main`, same pattern as 2026-12-15/16) - fast-forwarded
  local `main` onto it and pushed before continuing. Check `git branch`/`git status` for this at the start of
  every session.
- Closed the core "WH verdicts read (tickets past T-2)" gate: 23 tickets of T-2=2026-12-15 read live via the Zoho
  MCP - **2 new admissions** (274422/order 5132162 "we have sent wrong sku", 274426/order 5152574 "we have sent
  short qty"), 14 denials, 1 unrecognized ("Not received at warehouse"), 6 no_wh_comment.
- Closed the "provisional verdicts re-read (last 7 days)" gate: 7 stale `no_wh_comment` tickets re-read, all
  confirmed no admission.
- `wh_accepted` 213 -> 215. Pulled packer/manifester for the 2 newly-admitted orders into `eod_chain.json`,
  rebuilt `build_eod_auto.py` (for_date now 2026-12-15, 2/20 tickets admitted).
- Closed the complaint-baseline WH-verdict gap: 6 more tickets read the same way (1 denial, 5 no_wh_comment).
  `build_complaints.py` verdict gaps now 0.
- Pulled the one missing 7-day ClickHouse return-request chunk (2026-12-10..17), closing "returns pull covers
  through yesterday" (now 2026-08-26..2026-12-17, no gaps).
- Re-ran `build_swap.py`: picked up 7 new in-scope baseline swap complaints as cases automatically, closing the
  "swap complaints all covered by a case" gate (61/61, was 55/61).
- Pulled delivered-order daily counts for 2026-12-05..17 (ClickHouse `marketplace_order_status_log` event 70 +
  cancel/lost/RTO/test-user exclusions), closing "delivered-orders counts reach T-2".
- Rebuilt in order: `build_full_dataset.py`, `build_report.py`, `build_complaints.py`, `cmp_view_spec.py`,
  `build_monthly.py`, `archive_exports.py`, `swap_view_spec.py`, `build_html.py`.
- Tests: `test_wh_comment_classifier.py` 99/99, `test_complaints.py` 1 expected failure (photo backlog, see
  below), `node test_view_js.js wfr damage swap` all cells match.
- Gates: **18/25 green** (was 17/25 on 2026-12-16), 7 red, all the same 2 structural causes below.

Gates still red, same 2 structural causes, plus their downstream consequences (unchanged from 16 Dec's note):

## 1. cdn.platinumrx.in not in this environment's network allowlist

Confirmed still blocked this run (`curl` to the host returns `connect_rejected, HTTP 403` from the agent proxy).
Blocks every photo-read-dependent gate: 243 damage-tab complaint rows "Photo not read yet" (up from 222), the
"WFR root-cause inputs pending" complaints (399, up from 378), and 8 unpaired/unclassified swap cases that still
need their invoice/label photo read to get a return-state. An unattended run cannot approve `update_environment`
live - needs the owner to add the host once from an interactive session. This also leaves the order-swap export
and RCA root-cause export stuck at 2026-11-28, since their remaining inputs are image reads.

Scoping decision this run (lean-budget mandate, repeated from every run since 2026-11-28): the RCA export, swap
export, and the 399-complaint WFR root-cause-inputs backlog were deliberately NOT attempted - they need REST at
scale and/or photo reads that are network-blocked anyway. They need either REST restored at volume or a
dedicated, larger-budget session once the network allowlist is fixed.

## 2. Zoho Desk REST credentials missing (`pipeline/.zoho.env`)

Still absent. The MCP fallback covered this run's core (30 tickets), complaint-baseline (6 tickets) WH-verdict
gaps fine, but does not scale to the full RCA/swap chain's REST-only scripts across the full 90-day ticket
window.

To renew REST: Self Client at https://api-console.zoho.in (org 60026539570) -> Generate Code (scopes
`Desk.tickets.READ,Desk.basic.READ,Desk.search.READ`) -> `pipeline/.zoho.env` -> `python3
pipeline/zoho_exchange_code.py <code>`.
