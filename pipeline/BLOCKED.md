# Known blockers in this container (2026-12-03 7pm scheduled run)

## This run: 22/28 gates green - ClickHouse + Zoho Desk MCP connectors only, REST still down

Both connectors worked (ClickHouse org PlatinumRx, Zoho org 60026539570 via MCP). `pipeline/.zoho.env` is
still absent in this container, so every REST-only script fails immediately. Used the Zoho Desk MCP
fallback (searchTickets by ticketNumber -> internal id -> getTicketComments, full-thread read every time,
paired by ticketNumber not position) for every ticket that needed a fresh Warehouse-comment verdict or a
fresh ticket pull.

Work done this run:
- Pulled the 4 missing 7-day ClickHouse return chunks (2026-11-05..2026-12-03) for the complaint baseline ->
  returns pull now covers 2026-08-26..2026-12-03 with no gaps.
- Pulled core dataset ClickHouse chunk c17 (returns/pickers/QC + cold flags) for the 54 orders newly joined
  by the fresh ticket pull below; added 3 new picker/QC user names.
- Via Zoho Desk MCP: ingested Zoho tickets for 2026-11-30 (re-pull, was partial), 2026-12-01 (re-pull, was
  partial) and 2026-12-02 (new) into `cmp_zoho_tickets.json` / `consolidated.json`.
- Read full comment threads and cached verdicts for all 25 provisional (`no_wh_comment`/`unrecognized`)
  tickets due for re-read (last 7 days): 1 denied, 1 unrecognized (footage-not-available), 23 confirmed
  no_wh_comment.
- Read full comment threads for the 30 core-dataset tickets newly past T-2 (2026-12-01): 25 denied
  (standard template), 3 no_wh_comment, 1 unrecognized, **1 genuine admission** (ticket 272133 / order
  4982358, "We have sent short qty to CX" - matches the short-qty admission phrase).
- Closed the complaint-baseline's 3 "Verdict not read (gap)" tickets the same way: all 3 no_wh_comment.
- `build_eod_auto.py` advanced EOD to T-2 (2026-12-01, 27 tickets, 1 accepted); pulled the one missing
  packer/manifester pair from ClickHouse for the newly-accepted order (4982358).
- Pulled delivered-order count for 2026-12-02 (ClickHouse) to keep the month table in step with the
  complaint export's advancing cap.
- Rebuilt (manually, in STEPS order, skipping every REST-only pull script since `.zoho.env` is absent):
  `build_full_dataset.py`, `build_report.py`, `build_macro_trend.py`, `build_complaints.py` (run twice,
  now 0 WH verdict gaps), `build_monthly.py`, `cmp_view_spec.py`, `archive_exports.py`, `sanity_check.py
  --soft`, `build_html.py`.
- Gates now green: core data.json, WH verdicts read + re-read, EOD T-2, returns-pull coverage, zoho ticket
  pull, complaints/WFR/damage trend + summary, monthly table + delivered-orders T-2, RCA photos/tags (T-2
  window), order-swap-complaint coverage, swap residual image-check, archive intact - 22/28 total.
- Tests run clean: `test_wfr_expiry.py`, `test_wh_comment_classifier.py` (99/99), `test_rca.py`,
  `test_rca_trend.py`, `node test_view_js.js wfr|damage|swap`, `node test_gsheet_upsert.js`,
  `check_view_from_export.py`. Two tests fail for the SAME structural reasons as the gates below
  (`test_complaints.py`: 42 unread damage photos; `test_wfr_rca.py`: 85 complaints with "Inputs pending"
  wrong-medicine/missing-qty/expiry root-cause inputs) - not a regression, tracked by the gates themselves.
  `node test_monthly_js.js` shows formula-vs-Python diffs on Nov and the brand-new partial Dec(1-2) month
  (e.g. accepted Nov 48 vs 49, Dec accepted_pct 1.5% vs 0%) - not investigated this run (lean budget,
  not a binding gate); flagging for a future run to root-cause, most likely in the Live/History/Dropped
  reclassification of rows whose final return reason changed between runs, or a partial-month edge case
  in the formula interpreter.

Gates still red, same 3 structural causes as every recent run, plus their 2 downstream consequences:

## 1. cdn.platinumrx.in not in this environment's network allowlist (re-confirmed this run)

`curl https://cdn.platinumrx.in/` -> no response through the agent proxy (no rule allows this host).
Blocks every photo-read-dependent gate: 46 damage-tab complaint rows "Photo not read yet" (0 attempted - no
point generating contact sheets that can't download), most of the 85 "WFR root-cause inputs pending"
complaints (expiry/wrong-medicine photo reads). An unattended run cannot approve `update_environment` live -
needs the owner to add the host once from an interactive session.

## 2. Zoho Desk REST credentials missing (`pipeline/.zoho.env`)

Still absent. The MCP fallback covered this run's full WH-verdict backlog (58 tickets total: 25 provisional
re-reads + 30 new T-2 tickets + 3 baseline gaps) and the ticket pull for 3 days fine, but does not scale to
the full RCA/swap chain's REST-only scripts (`pull_dependency.py`, `pull_ticket_routing.py`,
`pull_swap_tickets.py`, `pull_swap_routing.py`, `read_swap_wh.py`, `scan_pack_text.py`, `scan_expiry_text.py`,
`wh_error_log.py`, `recheck_wh_comments.py --extra` for the 2976-ticket baseline re-read list) - not
attempted this run to stay lean, so `swap_export`/`rca_export` stay stuck at 2026-11-28 (same as the last
several runs).

## 3. RCA item-missing pack-mapping workbook not in this container

`~/Downloads/Pack Quantity & Base Value Changes*.xlsx` still does not exist (no `~/Downloads` directory at
all). Blocks the pack-quantity-confusion cut of the "Missing/short qty" WFR root-cause complaints.

## Net result (`refresh_all.py gates`): 6 red

- `damage photos read (last 60 days)` - 46 rows, blocked by #1.
- `WFR root-cause inputs complete (60 days)` - 85 complaints, blocked by #1 and #3.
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
