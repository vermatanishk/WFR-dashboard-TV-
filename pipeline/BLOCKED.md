# Known blockers in this container (2026-12-04 7pm scheduled run)

## This run: 22/28 gates green - ClickHouse + Zoho Desk MCP connectors only, REST still down

Both connectors worked (ClickHouse org PlatinumRx, Zoho org 60026539570 via MCP). `pipeline/.zoho.env` is
still absent in this container, so every REST-only script fails immediately. Used the Zoho Desk MCP
fallback (searchTickets by ticketNumber -> internal id -> getTicketComments, full-thread read every time,
paired by ticketNumber not position) for every ticket that needed a fresh Warehouse-comment verdict.

Work done this run (kept lean per the daily-budget note - no full dumps, ClickHouse results written straight
to files, no re-reads of large JSON):
- Pulled the 4 missing 7-day ClickHouse return chunks (6 Nov - 4 Dec) for the complaint baseline -> returns
  pull now covers 2026-08-26..2026-12-04 with no gaps.
- Via Zoho Desk MCP: read full comment threads and cached verdicts for the 28 core-dataset tickets newly
  past T-2 and the 4 provisional (`no_wh_comment`) tickets due for re-read (last 7 days) - 2 genuine new
  admissions found (272330/order 5010911 "we have sent wrong sku", 272318/order 4949172 "we have sent
  short qty"), the rest denied / no_wh_comment / unrecognized.
- Closed the complaint-baseline's 5 "Verdict not read (gap)" tickets the same way (all no_wh_comment except
  one `unrecognized` "it could be intransit damage" - 272323/order 5013818).
- Pulled packer/manifester (ClickHouse `marketplace_order_status_log` status 52/64) for the 2 newly-admitted
  orders and added them to `eod_chain.json`; `build_eod_auto.py` advanced EOD to T-2 (2026-12-02, 25
  tickets, 2 accepted).
- Pulled the ClickHouse delivered-order count query for 2026-11-24..2026-12-03 (10-day re-pull per the
  `build_monthly.py` docstring, since a later cancel/RTO/lost event can remove a day-old count) to keep the
  month table in step with the complaint export's advancing cap.
- Rebuilt in order: `build_full_dataset.py`, `build_report.py`, `build_macro_trend.py`, `build_complaints.py`
  (run twice, now 0 WH verdict gaps), `build_monthly.py`, `cmp_view_spec.py`, `archive_exports.py`,
  `sanity_check.py --soft`, `build_html.py`.
- Gates now green (22/28): core data.json, WH verdicts read + re-read, EOD T-2, returns-pull coverage, zoho
  ticket pull, complaints/WFR/damage trend + summary + monthly table, delivered-orders T-2, RCA photos/tags
  (T-2 window), order-swap-complaint coverage (72/72, closed the one gap from 2026-12-03 via the same MCP
  verdict read), swap residual image-check, archive intact.
- Tests run clean: `test_wh_comment_classifier.py` (99/99), `test_rca.py` (17/17), `test_rca_trend.py`,
  `test_wfr_expiry.py` (0 failures), `node test_view_js.js wfr|damage|swap` (0 diffs across 20000+ cells),
  `check_view_from_export.py` (0 mismatches/30132 cells). `test_wfr_rca.py` has 3 failures ("Inputs pending"
  for 97 complaints) - same structural cause as the gate below, not a regression.

Gates still red, same 3 structural causes as every recent run, plus their downstream consequences:

## 1. cdn.platinumrx.in not in this environment's network allowlist (re-confirmed this run)

`curl https://cdn.platinumrx.in/` -> CONNECT tunnel failed, 403 through the agent proxy (no rule allows
this host). Blocks every photo-read-dependent gate: 60 damage-tab complaint rows "Photo not read yet", most
of the 97 "WFR root-cause inputs pending" complaints (expiry/wrong-medicine photo reads). An unattended run
cannot approve `update_environment` live - needs the owner to add the host once from an interactive session.

## 2. Zoho Desk REST credentials missing (`pipeline/.zoho.env`)

Still absent. The MCP fallback covered this run's full WH-verdict backlog (37 tickets: 28 new T-2 + 4
provisional re-reads + 5 baseline gaps) fine, but does not scale to the full RCA/swap chain's REST-only
scripts (`pull_dependency.py`, `pull_ticket_routing.py`, `pull_swap_tickets.py`, `pull_swap_routing.py`,
`read_swap_wh.py`, `scan_pack_text.py`, `scan_expiry_text.py`, `wh_error_log.py`, `recheck_wh_comments.py
--extra` for the ~3000-ticket baseline re-read list) - not attempted this run to stay lean (one run a day
now, lean token budget), so `swap_export`/`rca_export` stay stuck at 2026-11-28 (same as the last several
runs).

## 3. RCA item-missing pack-mapping workbook not in this container

`~/Downloads/Pack Quantity & Base Value Changes*.xlsx` still does not exist (no `~/Downloads` directory at
all). Blocks the pack-quantity-confusion cut of the "Missing/short qty" WFR root-cause complaints.

## Net result (`refresh_all.py gates`): 6 red

- `damage photos read (last 60 days)` - 60 rows, blocked by #1.
- `WFR root-cause inputs complete (60 days)` - 97 complaints, blocked by #1 and #3.
- `order swap export` - through 2026-11-28, blocked by #2.
- `RCA export (root-cause columns)` - through 2026-11-28, blocked by #2.
- `Zoho Desk access` - blocked by #2 (this gate checks REST directly, not the MCP fallback).
- `sanity_check.py` - 4 failing checks, all downstream of #1/#2: the damage-photo backlog, and
  `swap_export`/`rca_export` sitting at 2026-11-28 instead of T-2.

## For the owner

Same asks as every recent run:
1. **Network**: approve the `cdn.platinumrx.in` allowlist prompt once interactively (or add the host in
   environment settings) - fixes every photo-read backlog permanently, which unblocks most of the rest.
2. **Zoho REST**: a persistence mechanism for `pipeline/.zoho.env`, or periodic interactive runs, to let the
   full RCA/swap chain run unattended.
3. The pack-mapping workbook needs to live somewhere this container can read it.

This routine is healthy (22/28 green this run) given what the MCP connectors and ClickHouse alone can
reach; the remaining reds are the same 3 external/structural asks that have recurred for weeks and need a
one-time owner action each.
