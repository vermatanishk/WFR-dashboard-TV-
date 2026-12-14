# Known blockers in this container (2026-12-14 7pm scheduled run)

## This run: 17/25 gates green (8 red) - ClickHouse + Zoho Desk MCP connectors both worked, REST still absent

Both connectors worked (ClickHouse org PlatinumRx, service PRx Nucleus; Zoho org 60026539570 via MCP).
`pipeline/.zoho.env` is still absent in this container, so every REST-only script fails immediately.
Used the Zoho Desk MCP fallback (searchTickets by ticketNumber -> internal id -> getTicketComments,
full-thread read every time, paired by ticketNumber not position) for the core/EOD/complaint-baseline
Warehouse-verdict backlog, and the ClickHouse MCP (chunked results auto-saved to a file, copied straight
into `zoho_raw90/` - no large payloads read into the session) for the return-request pulls and core order
joins.

**Mid-run correction worth flagging**: this session's `git checkout main` landed on a LOCAL `main` that
was 5 commits behind `origin/main` (stuck at the 2026-12-11 refresh instead of the already-pushed
2026-12-13 19:12 one) - `git fetch` had updated the remote-tracking ref but not the local branch. Two WIP
commits were built on that stale base before the mismatch was caught (comparing `ch_returns_c21.jsonl`
contents against origin's same-named file, which held different orders). Fixed by `git reset --hard
origin/main` and replaying this session's genuinely new work (saved as reusable scripts, not just
inline edits) on the correct base rather than attempting a JSON-blob merge of two diverged datasets.
Nothing was lost - the raw Zoho comment reads are ticket-content facts independent of which data.json
snapshot they're joined against - but it cost real session time. Lesson for next time: run `git fetch &&
git status` (or `git pull`) right after `checkout main`, not just `fetch`, before building on it.

Work done this run (after the correction):
- Closed all core + EOD + complaint-baseline Warehouse-verdict gaps via the MCP fallback: 135 ticket-
  comment reads total (102 for the core dataset + 34 for the complaint baseline's T-2 gap, one ticket,
  271849/273648, overlapping already-covered). 2 new genuine admissions found (not caught by the standard
  denial template "We have sent proper medicine to CX"): ticket 273935/order 5131713 ("We have sent short
  qty to CX") and ticket 273648/order 5116059 ("We have sent wrong sku to CX") - the latter independently
  confirmed by origin's own 2026-12-13 run, giving confidence the classifier and the MCP pairing-by-
  ticketNumber discipline are both holding up. `wh_accepted` 207 -> 208, `reconciles` holds.
- ClickHouse: pulled the final return-pull chunk (7-13 Dec) closing "returns pull covers through
  yesterday" (2026-08-26..2026-12-14, no gaps); added core chunk c22 (48 new orders' returns/pickers/qc,
  reusing an earlier same-session pull - no re-query needed) and delivered-order counts through 2026-12-13.
- Rebuilt in order: `build_full_dataset.py`, `build_report.py`, `build_eod_auto.py` (T-2 = 2026-12-12),
  `build_complaints.py` (baseline window extended to 2026-12-13), `build_monthly.py`, `cmp_view_spec.py`,
  `archive_exports.py`, `sanity_check.py --soft`, `build_html.py`.
- Tests: `test_wh_comment_classifier.py` (99/99), `test_complaints.py` (1 failure: unread damage
  photos - not a regression, see below), `node test_view_js.js wfr|damage` (0 diffs both).
- Gates: **17/25 green**, 8 red - same structural causes as every recent run (below), none new.

Gates still red, same 2 structural causes as every recent run, plus their downstream consequences:

## 1. cdn.platinumrx.in not in this environment's network allowlist (re-confirmed this run: CONNECT tunnel failed, 403)

Blocks every photo-read-dependent gate: 199 damage-tab complaint rows "Photo not read yet" (up from 188
as more days entered the 60-day window), the "WFR root-cause inputs pending" complaints (350, up from
326), and the 3 unpaired/unclassified swap cases that still need their invoice/label photo read to get a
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
