# Known blockers in this container (2026-12-11 7pm scheduled run)

## This run: 17/25 gates green (8 red) - ClickHouse + Zoho Desk MCP connectors both worked, REST still absent

Both connectors worked (ClickHouse org PlatinumRx, service PRx Nucleus; Zoho org 60026539570 via MCP).
`pipeline/.zoho.env` is still absent in this container, so every REST-only script fails immediately.
Used the Zoho Desk MCP fallback (searchTickets by ticketNumber -> internal id -> getTicketComments,
full-thread read every time, paired by ticketNumber not position) for the core/EOD/complaint-baseline
Warehouse-verdict backlog, and the ClickHouse MCP (chunked results auto-saved to a file, copied straight
into `zoho_raw90/` - no large payloads read into the session) for the complaint baseline's return-request
pulls.

Work done this run:
- ClickHouse: 4 complaint-baseline return-request chunks (13/20/27 Nov, 4 Dec windows) saved to
  `cmp_returns_*.json`, closing the "returns pull covers through yesterday" gate (now
  2026-08-26..2026-12-11, no gaps). Re-pulled the last ~10 days of delivered-order counts into
  `ch_delivered_daily.json` (now through 2026-12-11) so the month table could advance.
- Closed all core + EOD + complaint-baseline Warehouse-verdict gaps via the MCP fallback: 35 core/EOD
  tickets (23 past-T-2 + 12 provisional re-reads) + 11 complaint-baseline-only tickets (46 total,
  full-thread read every time, paired by ticketNumber). Result: 0 new admissions this run - all were
  `denied` (the standard "We have sent proper medicine to CX" template), `no_wh_comment`, or
  `unrecognized` ("Footage not found because it's too old order", x3). `wh_accepted` stayed at 205,
  `reconciles: true`.
- Rebuilt in order: `build_full_dataset.py`, `build_report.py`, `build_eod_auto.py` (for_date 2026-12-09,
  20 tickets, 0 accepted - consistent with the denial-only verdict batch above; picker/packer/qc/manifester
  chain not needed since there were no accepted tickets this EOD date), `build_complaints.py` (0 WH
  verdict gaps after the second ingest), `cmp_view_spec.py`, `build_monthly.py` (after a second
  ClickHouse pull to close the one-day delivered-count lag it exposed), `archive_exports.py`,
  `sanity_check.py --soft`, `build_html.py`.
- Gates: **17/25 green**, 8 red. Tests: `test_wh_comment_classifier.py` (99/99), `test_complaints.py`
  (1 failure: unread damage photos - not a regression, see below), `check_view_from_export.py`
  (0/30132 mismatches), `node test_view_js.js wfr|damage` (0 diffs both).

Gates still red, same 2 structural causes as every recent run, plus their downstream consequences:

## 1. cdn.platinumrx.in not in this environment's network allowlist (re-confirmed this run: CONNECT tunnel failed, 403)

Blocks every photo-read-dependent gate: 157 damage-tab complaint rows "Photo not read yet" (up from 144),
the "WFR root-cause inputs pending" complaints (269, up from 247), and the 3 unpaired/unclassified swap
cases that still need their invoice/label photo read to get a return-state. An unattended run cannot
approve `update_environment` live - needs the owner to add the host once from an interactive session.
(This also leaves the order-swap export and RCA root-cause export stuck at 2026-11-28, since their
remaining inputs are image reads.)

## 2. Zoho Desk REST credentials missing (`pipeline/.zoho.env`)

Still absent. The MCP fallback covered this run's full WH-verdict backlog (core + EOD + complaint
baseline, 46 tickets) fine, but does not scale to the full RCA/swap chain's REST-only scripts
(`pull_dependency.py`, `pull_ticket_routing.py`, `pull_swap_tickets.py`, `pull_swap_routing.py`) across
the full 90-day ticket window at the rate needed to catch the swap/RCA exports up from 2026-11-28 to
today in one session, nor the two residual "swap complaint without a case" gaps (new this run: 5041089,
5099792 - the latter traced live to ticket 273461, a genuine swap complaint typed under the wrong
sub-disposition) - those need either the REST token renewed, or a session with a larger budget set
aside specifically for the by-hand MCP recipe at that scale.

To renew REST: Self Client at https://api-console.zoho.in (org 60026539570) -> Generate Code (scopes
`Desk.tickets.READ,Desk.basic.READ,Desk.search.READ`) -> `pipeline/.zoho.env` -> `python3
pipeline/zoho_exchange_code.py <code>`.
