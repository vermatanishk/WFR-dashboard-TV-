# Known blockers in this container (2026-12-01 7pm scheduled run)

## This run: 24/28 gates green (up from 18/24 last run) - ClickHouse + Zoho Desk MCP connectors only, REST still down

Both connectors worked (ClickHouse org PlatinumRx, Zoho org 60026539570 via MCP). `pipeline/.zoho.env` is
still absent in this container, so every REST-only script would fail immediately. Used the Zoho Desk MCP
fallback (searchTickets by ticketNumber -> internal id -> getTicketComments, full-thread read every time,
paired by ticketNumber not position) for the small number of new tickets that needed a Warehouse-comment
verdict this run - cheap because the backlog was only 1-2 days wide.

Work done this run:
- `extend_consolidated.py` + a fresh ClickHouse core chunk (`ch_*_c16.jsonl`, 20 orders: returns/pickers/qc/cold)
  advanced the core 90-day dataset (data.json) from 2026-11-28 to 2026-11-30 (2923 tickets).
- Read full comment threads (via Zoho Desk MCP) and cached verdicts for the 6 new core tickets past T-2
  (2026-11-29): 1 no_wh_comment, 5 denied (standard "We have sent proper medicine to CX" template) -
  consistent with `build_eod_auto.py`'s independent read of the same day (6 tickets, 0 accepted).
- Pulled the missing `cmp_returns_20261124_20261201.json` ClickHouse chunk (closed "returns pull covers
  through yesterday": now 2026-08-26..2026-12-01, gaps=[]).
- Read full threads for the 4 complaint-baseline "WH verdict gap" tickets (271726/271736/271785/271772) -
  all no_wh_comment (L2-only threads, no Warehouse-role commenter).
- Re-ran `build_complaints.py`, `build_eod_auto.py`, `build_macro_trend.py`, `build_monthly.py` (+ 1 new
  ClickHouse delivered-orders day, 2026-11-30: 8,412), `cmp_view_spec.py`, `archive_exports.py`,
  `sanity_check.py --soft`, `build_html.py`. complaints/WFR/damage/swap-baseline exports now reach
  2026-11-30; core dataset, EOD and delivered-order counts reach T-1/T-2 as designed.
- Gates: core data.json, WH verdict coverage + re-read, EOD T-2, returns-pull coverage, zoho ticket pull,
  complaints/WFR/damage trend+summary, monthly table, order-swap-complaint coverage, swap residual
  image-check, RCA photos/tags (T-2 window), archive intact - all green.

Gates still red, same 3 structural causes as every recent run, plus their 2 downstream consequences:

## 1. cdn.platinumrx.in not in this environment's network allowlist (re-confirmed this run)

`curl https://cdn.platinumrx.in/` -> `CONNECT tunnel failed, response 403`. Blocks every photo-read-dependent
gate: 25 damage-tab complaint rows "Photo not read yet" (0 attempted - no point generating contact sheets
that can't download), part of the 31 "WFR root-cause inputs pending" complaints (expiry/wrong-medicine photo
reads), and the `swap_export` / `rca_export` advance past 2026-11-28 (both chains need new-order photo reads
before they can move to T-2 = 2026-11-29). An unattended run cannot approve `update_environment` live - needs
the owner to add the host once from an interactive session.

## 2. Zoho Desk REST credentials missing (`pipeline/.zoho.env`)

Still absent. The MCP fallback covered this run's small (1-2 day) ticket/verdict backlog fine, but does not
scale to the full RCA chain's REST-only scripts (`pull_dependency.py`, `pull_ticket_routing.py`,
`pull_swap_tickets.py`, `pull_swap_routing.py`, `read_swap_wh.py`, `scan_pack_text.py`, `scan_expiry_text.py`,
`wh_error_log.py`) - not attempted this run to stay lean, contributing to the `swap_export`/`rca_export`
staleness and the un-downloaded Warehouse error log sheet (refresh_all.py pending item 0).

## 3. RCA item-missing pack-mapping workbook not in this container

`~/Downloads/Pack Quantity & Base Value Changes*.xlsx` still does not exist (no `~/Downloads` directory at
all). Blocks the pack-quantity-confusion cut of the "Missing/short qty" WFR root-cause complaints (part of
the 31 "Inputs pending").

## Net result (`refresh_all.py gates`): 4 red

- `damage photos read (last 60 days)` - 25 rows, blocked by #1.
- `WFR root-cause inputs complete (60 days)` - 31 complaints, blocked by #1 and #3.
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

This routine is healthy and improving (24/28 green this run vs 18/24 last run) by closing what the MCP
connectors and ClickHouse alone can reach; the remaining reds are the same 3 external/structural asks that
have recurred for weeks and need a one-time owner action each.
