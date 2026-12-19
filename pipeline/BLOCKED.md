# Known blockers in this container (2026-12-19 7pm scheduled run)

## This run: 17/25 gates green (8 red) - same 2 structural causes as every recent run

**Recovery note first:** the 2026-12-18 run had committed its work (`f57151d`, 18/25 gates) but ended in a
**detached HEAD** - never merged into `main` or pushed, so the live dashboard was still stuck on the 2026-12-17
refresh for a full day. Fast-forwarded local `main` onto `f57151d` and pushed it at the start of this run before
doing anything else. If a future run ends up detached again, check `git status` / `git branch` and fast-forward
`main` before starting new work - don't silently build on top of a detached commit that never reaches origin.

Both connectors worked this run (ClickHouse org PlatinumRx, service PRx Nucleus; Zoho org 60026539570 via MCP).
`pipeline/.zoho.env` is still absent, so REST-only scripts (`pull_complaint_tickets.py`, `recheck_wh_comments.py`,
`pull_dependency.py`, `pull_ticket_routing.py`, `pull_swap_tickets.py`, `pull_swap_routing.py`, `read_swap_wh.py`,
`scan_pack_text.py`, `scan_expiry_text.py`) cannot run; the core/EOD/complaint-baseline layers were refreshed by
hand with the Zoho Desk MCP fallback (searchTickets by ticketNumber -> internal id -> getTicketComments, full-thread
read every time, classified with `wh_comment_classifier.classify_wh_comments()` via `ingest_wh.py`, paired by
ticketNumber never by position) and the ClickHouse MCP (results saved straight to files with large-result auto-save
or by directly copying the file `run_select_query` wrote, kept out of context per the lean-budget mandate).

Work done this run:
- Fixed the detached-HEAD/unpushed-main issue above (fast-forward + push `f57151d`).
- Pulled the 4 trailing ClickHouse `cmp_returns_*` chunks (21 Nov - 19 Dec), closing "returns pull covers through
  yesterday" (now 2026-08-26..2026-12-19, no gaps).
- Closed the core "WH verdicts read (tickets past T-2)" gate: 32 newly-surfaced tickets of T-2=2026-12-17 read live
  via the Zoho MCP - **1 new admission** (274736, order 5085715, "we have sent wrong sku to CX") -> `wh_accepted`
  216 -> 217. Pulled its packer/manifester (status 52/64) into `eod_chain.json` to complete the EOD chain.
- Closed the "provisional verdicts re-read (last 7 days)" gate: 14 stale `no_wh_comment`/`unrecognized` tickets
  re-read live - 0 new admissions (11 denials, 2 no_wh_comment confirmed, 1 unrecognized footage-not-available note).
- Closed the complaint-baseline WH-verdict gap: 13 more tickets read the same way (4 denials, 9 no_wh_comment).
  `build_complaints.py` verdict gaps now 0.
- Rebuilt EOD tab for T-2=2026-12-17 (`build_eod_auto.py`): 1 admission (order 5085715), full picker/packer/qc/
  manifester chain.
- Pulled the last 10 days of `ch_delivered_daily.json` (Dec 9-18, late-event re-pull per `build_monthly.py`'s
  own instruction) so the month table and macro trend table both reach T-2/complaint cap with no gap.
- Rebuilt in order: `build_full_dataset.py`, `build_report.py`, `build_complaints.py`, `cmp_view_spec.py`,
  `build_macro_trend.py`, `build_monthly.py`, `archive_exports.py`, `build_html.py`.
- Tests: `test_wh_comment_classifier.py` 99/99, `test_complaints.py` 1 expected failure (photo backlog, see
  below), `node test_view_js.js wfr damage swap` all cells match.
- Gates: **17/25 green** (was 18/25 on 2026-12-18 before counting the swap-complaint-coverage/sanity gates that
  moved with the extra pulls; net effect this run is the same 2 structural causes, now with one fewer unpaired
  swap complaint: 2 -> 1 missing a case).

Gates still red, same 2 structural causes, plus their downstream consequences (unchanged from recent runs):

## 1. cdn.platinumrx.in not in this environment's network allowlist

Confirmed still blocked this run (`curl` to the host returns `connect_rejected, HTTP 403` from the agent proxy).
Blocks every photo-read-dependent gate: 274 damage-tab complaint rows "Photo not read yet" (up from 258), the
"WFR root-cause inputs pending" complaints (443, up from 426), and 9 unpaired/unclassified swap cases that still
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

Still absent. The MCP fallback covered this run's core (32 tickets), provisional re-read (14 tickets), and
complaint-baseline (13 tickets) WH-verdict gaps fine, but does not scale to the full RCA/swap chain's REST-only
scripts across the full 90-day ticket window.

To renew REST: Self Client at https://api-console.zoho.in (org 60026539570) -> Generate Code (scopes
`Desk.tickets.READ,Desk.basic.READ,Desk.search.READ`) -> `pipeline/.zoho.env` -> `python3
pipeline/zoho_exchange_code.py <code>`.
