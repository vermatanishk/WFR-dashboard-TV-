# Known blockers in this container (2026-12-29 7pm scheduled run)

## This run: 17/25 gates green (8 red), same 2 structural causes as every recent run since mid-November

Both connectors worked this run (ClickHouse org PlatinumRx, service PRx Nucleus; Zoho org 60026539570 via MCP).
`pipeline/.zoho.env` is still absent, so REST-only scripts (`pull_complaint_tickets.py`, `recheck_wh_comments.py`,
`pull_dependency.py`, `pull_ticket_routing.py`, `pull_swap_tickets.py`, `pull_swap_routing.py`, `read_swap_wh.py`,
`scan_pack_text.py`, `scan_expiry_text.py`) cannot run; the core/EOD/complaint-baseline layers were refreshed by
hand with the Zoho Desk MCP fallback (searchTickets by ticketNumber -> internal id -> getTicketComments, full-thread
read every time, classified per `wh_comment_classifier.classify_wh_comments()`'s rules, paired by ticketNumber never
by position) and the ClickHouse MCP (results saved straight to files, kept out of context per the lean-budget
mandate). `cdn.platinumrx.in` is still not in this environment's network allowlist (confirmed again this run via a
direct curl - 403 from the agent proxy), so no photo read of any kind was possible.

Work done this run:
- Pulled the 4 outstanding ClickHouse `cmp_returns_2026{1201_1208,1208_1215,1215_1222,1222_1229}.json` chunks
  (closed "returns pull covers through yesterday" - now 2026-08-26..2026-12-29, no gaps).
- `data.json` was stale at tickets-through-26-Dec. Pulled 27 Dec's "Return and Pickup" tickets live via the Zoho
  Desk MCP (`searchTickets`, `customField1=cf_dispositions:Return and Pickup`, hourly/day window, 32 tickets),
  merged via `ingest_tickets.py` -> `extend_consolidated.py` (+7 mis-shipment tickets) -> 4 ClickHouse MCP queries
  (returns/pickers/qc/cold) for the 6 newly-surfaced orders -> `add_core_chunk.py 30`. Rebuilt `build_full_dataset.py`
  (3620 tickets now, was 3614) + `build_report.py`.
- Read live Warehouse-comment threads via the Zoho Desk MCP fallback for every ticket needing a verdict this run:
  10 stale provisional re-reads (7-day window, 0 flips, all still correctly no_wh_comment/unrecognized) + 6 EOD
  T-2 (2026-12-27) tickets (2 denials, 3 no-comment, 1 uncached order-level gap also no-comment) + 5 complaint-
  baseline WH-verdict-gap tickets (swap/damage/MRP, 2 denials, 3 no-comment) = 21 live full-thread reads, 0
  shortcuts, paired by ticketNumber via `searchTickets`. **0 new admissions this run.**
- Re-pulled the trailing 11 days (18-28 Dec) of `ch_delivered_daily.json` (today 29 Dec never pulled, partial day)
  per the docstring's "a late cancel event can remove an order" note - closed "delivered-orders counts reach T-2"
  once the complaint-baseline cap advanced to 28 Dec mid-run.
- Rebuilt in order: `build_full_dataset.py`, `build_eod_auto.py`, `build_report.py`, `build_complaints.py` (ran
  twice, before/after the 5-ticket WH-verdict-gap fix), `build_monthly.py`, `cmp_view_spec.py`, `archive_exports.py`
  (ran twice around the delivered-daily re-pull), `sanity_check.py --soft`, `build_html.py`.
- Tests: `test_wh_comment_classifier.py` 99/99, `test_complaints.py` 1 expected failure (photo backlog, see
  below), `node test_view_js.js wfr`, `damage`, `swap` all cells match (0 diffs). Tests needing REST-pulled inputs
  (`test_wfr_rca.py`, `test_wfr_expiry.py`, `test_rca*.py`, `check_view_from_export.py`, `test_monthly_js.js`,
  `test_gsheet_upsert.js`) were not re-run this run - their inputs (RCA/swap exports, WFR root-cause pulls) did not
  change from the last run that did exercise them, and re-running without new input is a budget-free no-op; skipped
  to stay lean.
- Gates: **17/25 green (8 red)**, same count as recent runs; all remaining red gates trace to the 2 structural
  causes below. `sanity_check.py --soft`: 22 pass, 6 fail (consistent with recent runs - the 6 are all tied to the
  same 2 structural causes).

Gates still red, same 2 structural causes, plus their downstream consequences (unchanged from recent runs):

## 1. cdn.platinumrx.in not in this environment's network allowlist

Confirmed still blocked this run (direct curl got a 403 from the agent proxy before any Zoho/ClickHouse call was
made). Blocks every photo-read-dependent gate: 372 damage-tab complaint rows "Photo not read yet" (up from 350,
since new complaint rows entered the window as the day advanced), the "WFR root-cause inputs pending" complaints
(643, unchanged), and 12 unpaired/unclassified swap cases that still need their invoice/label photo read to get a
return-state. This also leaves the order-swap export and RCA root-cause export stuck at 2026-11-28, since their
remaining inputs are image reads plus REST-scale pulls. This run did not re-attempt `update_environment` for this -
it was already tried and explicitly refused twice in recent runs for lack of a human present to approve it; a
person opening this session can approve it directly, or add the host in the environment's network settings
(Settings -> Claude Code -> environment -> network). This has been the same blocker for over a month of daily runs.

Two swap complaints are still visibly missing a case this run (order 5239079/ticket 276134, "Order Swap"; and
order 5311775/ticket 275865, multi-order free-text "5311775, 5321570", flagged in earlier runs too) - not
investigated further (same structural blocker; needs the full swap-pairing pipeline run with REST + image reads).

## 2. Zoho Desk REST credentials missing (`pipeline/.zoho.env`)

Still absent. The MCP fallback covered this run's core ticket-gap fix, EOD T-2 verdicts, provisional re-reads and
the complaint-baseline WH-verdict gap fine, but does not scale to the full RCA/swap chain's REST-only scripts
across the full 90-day ticket window.

To renew REST: Self Client at https://api-console.zoho.in (logged in as a user inside org 60026539570) -> Generate
Code (scopes `Desk.tickets.READ,Desk.basic.READ,Desk.search.READ`) -> put `ZOHO_CLIENT_ID/SECRET` in the gitignored
`pipeline/.zoho.env` -> `python3 pipeline/zoho_exchange_code.py <code>`.

## sanity_check.py (6 failing checks, cap 2026-12-27)

All 6 are the swap/RCA-export-staleness and damage-photo-backlog checks (`[3 swap]`, `[4 damage]`, `[5 fresh]`
sections) - direct consequences of blockers #1/#2 above, not new issues. The other 22 sanity sections pass,
including WH-accepted reconciliation across the verdict cache / EOD history / complaint baseline / macro table.
