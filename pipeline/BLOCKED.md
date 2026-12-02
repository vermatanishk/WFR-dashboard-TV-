# Known blockers in this container (2026-12-02 7pm scheduled run)

## This run: 24/28 gates green (up from 21/28 at the start of this run) - ClickHouse + Zoho Desk MCP connectors only, REST still down

Both connectors worked (ClickHouse org PlatinumRx, Zoho org 60026539570 via MCP). `pipeline/.zoho.env` is
still absent in this container, so every REST-only script fails immediately. Used the Zoho Desk MCP
fallback (searchTickets by ticketNumber -> internal id -> getTicketComments, full-thread read every time,
paired by ticketNumber not position) for every ticket that needed a fresh Warehouse-comment verdict.

Work done this run:
- Pulled the 4 missing 7-day ClickHouse return chunks (2026-11-04..2026-12-02) -> returns pull now covers
  2026-08-26..2026-12-02 with no gaps.
- Read full comment threads via the Zoho Desk MCP and cached verdicts for all 14 core dataset tickets past
  T-2 that had none (2026-11-30 tickets): 10 denied (standard template), 3 no_wh_comment, 1 unrecognized
  (footage_missing) - 0 admissions in this batch.
- Closed the complaint-baseline's 9 "Verdict not read (gap)" tickets the same way: 2 denied, 6 no_wh_comment,
  **1 genuine admission** (ticket 271933 / order 4988641, "We have sent mismatch batch number of medicine to
  CX" - matches the mismatch-batch admission phrase).
- `build_eod_auto.py` advanced EOD to T-2 (2026-11-30, 13 tickets, 1 accepted); pulled the one missing
  packer/manifester pair from ClickHouse for the newly-accepted order (4958579).
- Pulled delivered-order counts for 2026-11-28..2026-12-01 (ClickHouse) to keep the month table in step with
  the complaint export's advancing cap.
- Rebuilt: `build_full_dataset.py`, `build_report.py`, `build_complaints.py` (now 0 WH verdict gaps),
  `build_macro_trend.py`, `build_monthly.py`, `cmp_view_spec.py`, `archive_exports.py`, `sanity_check.py
  --soft`, `build_html.py`.
- Gates: core data.json, WH verdicts read + re-read, EOD T-2, returns-pull coverage, zoho ticket pull,
  complaints/WFR/damage trend + summary, monthly table, RCA photos/tags (T-2 window), order-swap-complaint
  coverage, swap residual image-check, archive intact - all green.

Gates still red, same 3 structural causes as every recent run, plus their 2 downstream consequences:

## 1. cdn.platinumrx.in not in this environment's network allowlist (re-confirmed this run)

`curl https://cdn.platinumrx.in/` -> `CONNECT tunnel failed, response 403 (agent proxy: no rule or network
setting allows this host)`. Blocks every photo-read-dependent gate: 39 damage-tab complaint rows "Photo not
read yet" (0 attempted - no point generating contact sheets that can't download), part of the 48 "WFR
root-cause inputs pending" complaints (expiry/wrong-medicine photo reads), and the `swap_export` /
`rca_export` advance past 2026-11-28 (both chains need new-order photo reads before they can move to T-2).
An unattended run cannot approve `update_environment` live - needs the owner to add the host once from an
interactive session.

## 2. Zoho Desk REST credentials missing (`pipeline/.zoho.env`)

Still absent. The MCP fallback covered this run's full WH-verdict backlog (23 tickets total) fine, but does
not scale to the full RCA/swap chain's REST-only scripts (`pull_dependency.py`, `pull_ticket_routing.py`,
`pull_swap_tickets.py`, `pull_swap_routing.py`, `read_swap_wh.py`, `scan_pack_text.py`, `scan_expiry_text.py`,
`wh_error_log.py`) - not attempted this run to stay lean, contributing to the `swap_export`/`rca_export`
staleness.

## 3. RCA item-missing pack-mapping workbook not in this container

`~/Downloads/Pack Quantity & Base Value Changes*.xlsx` still does not exist (no `~/Downloads` directory at
all). Blocks the pack-quantity-confusion cut of the "Missing/short qty" WFR root-cause complaints (part of
the 48 "Inputs pending").

## Net result (`refresh_all.py gates`): 4 red

- `damage photos read (last 60 days)` - 39 rows, blocked by #1.
- `WFR root-cause inputs complete (60 days)` - 48 complaints, blocked by #1 and #3.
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

This routine is healthy (24/28 green this run, same floor as recent runs) given what the MCP connectors and
ClickHouse alone can reach; the remaining reds are the same 3 external/structural asks that have recurred
for weeks and need a one-time owner action each.
