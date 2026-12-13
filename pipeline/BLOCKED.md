# Known blockers in this container (2026-12-13 7pm scheduled run)

## This run: 17/25 gates green (8 red) - ClickHouse + Zoho Desk MCP connectors both worked, REST still absent

Both connectors worked (ClickHouse org PlatinumRx, service PRx Nucleus; Zoho org 60026539570 via MCP).
`pipeline/.zoho.env` is still absent in this container, so every REST-only script fails immediately.
Used the Zoho Desk MCP fallback (searchTickets by ticketNumber -> internal id -> getTicketComments,
full-thread read every time, paired by ticketNumber not position) for the core WH-verdict backlog, and
the ClickHouse MCP (chunked results auto-saved to a file, copied straight into `zoho_raw90/` - no large
payloads read into the session) for the complaint baseline's return-request pull and the delivered-orders
re-check.

Work done this run:
- Closed all core + EOD Warehouse-verdict gaps via the MCP fallback: 29 tickets past T-2 + 9 provisional
  re-reads (0 new admissions - 21 denials, 15 no_wh_comment, 2 unrecognized/footage-not-found variants).
  `wh_accepted` stays at 207, `reconciles` holds. Rebuilt `build_full_dataset.py` / `build_report.py` /
  `build_eod_auto.py` (for_date 2026-12-11, 24 tickets, 0 accepted).
- ClickHouse: pulled the final complaint-baseline return chunk (9-13 Dec, 961 rows), closing the
  "returns pull covers through yesterday" gate (2026-08-26..2026-12-13, no gaps). Hit the same
  `x.order_id` column-aliasing bug as the 2026-12-12 run (`SELECT x.*` keeps the qualified name) -
  fixed the same way, by renaming the key in the saved file before `build_complaints.py`.
- Re-pulled/re-checked the last ~10 days of delivered-order counts (status-70 event, later-event
  re-check) into `ch_delivered_daily.json`, closing "delivered-orders counts reach T-2".
- Rebuilt in order: `build_complaints.py`, `cmp_view_spec.py`, `build_monthly.py`, `archive_exports.py`,
  `sanity_check.py --soft`, `build_html.py`. Skipped `recheck_wh_comments.py --extra` this run (0 WH
  verdict gaps in the complaint baseline already, so it would have been a no-op at ~20-45 min cost) -
  this is the only deliberate scope-narrowing from the full daily checklist, done to keep this once-a-day
  run lean per this run's token budget.
- **Did NOT re-verify the full 60-day ClickHouse return-request window this Sunday** (the plan output
  listed 9 chunks; only the last/gap-closing one was pulled) - the coverage gate only needs the gap
  closed, not every already-covered day's status re-checked, and the full re-verification is expensive.
  If status drift across Oct-Nov return requests is suspected, run it as a dedicated pass.
- Tests: `test_wh_comment_classifier.py` (99/99), `test_complaints.py` (1 failure: unread damage
  photos - not a regression, see below), `check_view_from_export.py` (0/30132 mismatches),
  `node test_view_js.js wfr|damage` (0 diffs both).
- Gates: **17/25 green**, 8 red.

Gates still red, same 2 structural causes as every recent run, plus their downstream consequences:

## 1. cdn.platinumrx.in not in this environment's network allowlist (re-confirmed this run: CONNECT tunnel failed, 403)

Blocks every photo-read-dependent gate: 188 damage-tab complaint rows "Photo not read yet" (up from 174
as more days entered the 60-day window), the "WFR root-cause inputs pending" complaints (326, up from
296), and the 3 unpaired/unclassified swap cases that still need their invoice/label photo read to get a
return-state. An unattended run cannot approve `update_environment` live - needs the owner to add the
host once from an interactive session. (This also leaves the order-swap export and RCA root-cause export
stuck at 2026-11-28, since their remaining inputs are image reads.)

## 2. Zoho Desk REST credentials missing (`pipeline/.zoho.env`)

Still absent. The MCP fallback covered this run's full WH-verdict backlog (38 tickets) fine, but does not
scale to the full RCA/swap chain's REST-only scripts (`pull_dependency.py`, `pull_ticket_routing.py`,
`pull_swap_tickets.py`, `pull_swap_routing.py`) across the full 90-day ticket window at the rate needed to
catch the swap/RCA exports up from 2026-11-28 to today in one lean session, nor the 3 residual "swap
complaint without a case" gaps (4996883, 5041089, 5087749) - those need either the REST token renewed, or
a session with a larger budget set aside specifically for the by-hand MCP recipe at that scale.

To renew REST: Self Client at https://api-console.zoho.in (org 60026539570) -> Generate Code (scopes
`Desk.tickets.READ,Desk.basic.READ,Desk.search.READ`) -> `pipeline/.zoho.env` -> `python3
pipeline/zoho_exchange_code.py <code>`.
