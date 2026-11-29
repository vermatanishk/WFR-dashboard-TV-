# Known blockers in this container (2026-11-29 7pm scheduled run, Sunday - full 60-day return re-pull)

## This run: 17/24 gates green via the ClickHouse + Zoho Desk MCP connectors only

Both connectors worked (ClickHouse org PlatinumRx, Zoho org 60026539570). `pipeline/.zoho.env` is
still absent, so every REST-only script fails immediately - same as every recent unattended run.
Work done this run:

- ClickHouse complaint-baseline returns pull: all 9 of the 7-day chunks `refresh_all.py plan` listed for the Sunday
  full 60-day re-pull (30 Sep - 29 Nov), closing the "returns pull covers through yesterday" gate.
- Core dataset: added chunk c15 (ClickHouse returns/pickers/QC/cold-flag join + `user_names.json` lookups) for the
  53 orders `extend_consolidated.py` surfaced from the Nov 26-28 Zoho ticket pull (done via the Desk MCP fallback -
  `searchTickets customField1="cf_dispositions:Return and Pickup"` one UTC day per call, `ingest_tickets.py` +
  `extend_consolidated.py`, since REST is down). Core "zoho complaint tickets" and "returns pull" gates were stale by
  1-2 days at the start of this run; both are now current.
- Core WH verdicts: 27 tickets past T-2 with no cached verdict (closing the "core WH verdicts read" gate) + 15
  provisional (`no_wh_comment`/`unrecognized`) verdicts re-read (closing the "provisional verdicts re-read" gate) +
  3 more gap tickets surfaced by `build_complaints.py` (Order swap / MRP dispositions) - all read live via the Zoho
  Desk MCP fallback (`searchTickets` by ticketNumber -> `getTicketComments`, paired by ticketNumber as always) and
  classified with the real `wh_comment_classifier` logic via `ingest_wh.py`: 2 new admissions this run (271485/order
  4916110 "we have sent expired medicine to CX"; one MRP ticket read as a neutral inventory-confirmation note, not an
  admission), the rest denials / no-comment / unrecognized (footage-not-available / batch-not-our-inventory notes).
- `build_eod_auto.py`: advanced the EOD tab to 2026-11-27 (T-2). 2 orders (4945278, 4916110) were missing their
  packer/manifester status-log rows; pulled via ClickHouse (`current_status_id IN (52,64)`) and added to
  `zoho_raw90/eod_chain.json`.
- Ran the full local (non-REST) build/complaints/archive/html chain: `build_full_dataset`, `build_report`,
  `build_eod_auto`, `build_macro_trend`, `build_complaints` (two passes), `cmp_view_spec`, `archive_exports`,
  `sanity_check.py --soft`, `build_html`, and the tests that don't need fresh photo/RCA/item-tag inputs
  (`test_wh_comment_classifier` 99/99, `test_rca` 17/17, `test_rca_trend`) - all clean.
- `pull_ticket_routing.py`, `pull_dependency.py`, `recheck_wh_comments.py` (full-backlog run), `pull_swap_tickets.py`,
  `pull_swap_routing.py`, `read_swap_wh.py`, `scan_pack_text.py`, `check_complaints_live.py`, `wh_error_log.py`: all
  REST-only, skipped (no `.zoho.env`). `wh_text_check.json`'s cache has 0 hard gaps (gate green), so nothing this
  skip touches is a correctness gap today, only thoroughness. The Warehouse error-log Google Sheet was NOT
  re-downloaded this run (no Drive MCP call made) - `sanity_check.py` section 7 flags 2 logged orders
  (4931916, 4947345) whose Tab-1 ticket is `no_return_record` rather than `wh_accepted`, same as noted in recent runs.

Gates still red, same 3 structural causes as every recent run (see below): damage/RCA photos (network), RCA
item-missing tags (workbook), Zoho Desk REST access, plus the swap/RCA export dates (2026-11-26) and
`test_complaints.py`/`test_wfr_rca.py` failures that are direct consequences of the photo/tag backlog, not new
regressions. `sanity_check.py --soft` output: 20 pass, 7 fail, all tracing to those causes.

## 1. Zoho Desk REST credentials missing (`pipeline/.zoho.env`)

Still absent. Blocks `pull_dependency.py`, `pull_ticket_routing.py`, `pull_swap_tickets.py`, `pull_swap_routing.py`,
`scan_pack_text.py`, `check_complaints_live.py`, `wh_error_log.py` (Drive-sheet merge), and the full-backlog
WH-comment recheck (`recheck_wh_comments.py`). The MCP fallback (`searchTickets` + per-ticket `getTicketComments`)
works and was used for the full set of gate-critical reads this run (45 ticket comment-reads total), but it costs
roughly one tool round-trip per ticket, so it only scales to what a gate actually requires, not the full backlog.

## 2. cdn.platinumrx.in not in this environment's network allowlist

Re-confirmed this run with a direct curl request (`CONNECT tunnel failed, response 403`). Blocks:
- 25 damage/RCA complaint rows "Photo not read yet" in the sanity window (ClickHouse image-URL pull works fine,
  only the image *download* is blocked).
- Every RCA image read (expiry/wrong-medicine/damage photo evidence) - this is also why the Wrong-medicine WFR
  root-cause complaints stay "Inputs pending": their cut needs a photo read before classification can run.
- The 1 residual swap case (4923220) that needs an image check to pair.
- `rca_export.json` / `swap_export.json` therefore still read through 2026-11-26 (one day behind complaints/core).

An unattended run cannot get live approval for `update_environment`, so this needs the owner to add the host once
from an interactive session (see "For the owner" below).

## 3. RCA item-missing tags: pack-mapping workbook not in this container

`~/Downloads/Pack Quantity & Base Value Changes*.xlsx` still does not exist in this container, so the 25 orders
flagged "Tags pending" in the T-2 window cannot be tagged. Manual-pull input per CLAUDE.md, not something a session
can regenerate itself.

## For the owner

Same three structural asks as every recent run:
1. **Zoho REST**: a persistence mechanism for `pipeline/.zoho.env` in the unattended container, or re-running the
   daily refresh from an interactive session periodically to close the REST-only gaps (routing history, full WH
   backlog recheck, swap ticket/routing pulls, Warehouse error-log sheet merge).
2. **Network**: start this routine with "Run now" once and approve the `cdn.platinumrx.in` allowlist prompt when
   it's shown interactively (or add the host in environment settings directly) - fixes the photo-read backlog
   permanently for every future scheduled run too.
3. The pack-mapping workbook needs to live somewhere this container can read it (committed gitignored, or
   re-uploaded each interactive session) for item-missing tagging to run unattended.

All three are one-time or few-minute actions in an interactive session. This is now at least the 7th consecutive
scheduled run blocked on the same three items (23-29 Nov) - the daily routine is otherwise healthy and self-closing
every other gate, so these are worth prioritizing.
