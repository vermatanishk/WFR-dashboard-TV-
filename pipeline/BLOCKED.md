# Known blockers in this container (2026-11-30 7pm scheduled run)

## This run: 18/24 gates green (ClickHouse + Zoho Desk MCP connectors only, REST still down)

Both connectors worked (ClickHouse org PlatinumRx, Zoho org 60026539570). `pipeline/.zoho.env` is still
absent in this container, so every REST-only script (`pull_complaint_tickets.py`, `recheck_wh_comments.py`,
`pull_dependency.py`, `pull_ticket_routing.py`, `pull_swap_tickets.py`, `pull_swap_routing.py`,
`read_swap_wh.py`, `scan_pack_text.py`, `scan_expiry_text.py`, `wh_error_log.py`) would fail immediately -
same as every unattended run since 2026-11-23. This run did not need to invoke them: an interactive session
earlier today (2026-11-30, commits up to `15e096e`) had already pulled Zoho tickets through today and read
Warehouse verdicts with 0 gaps, so this run built on that instead of re-pulling.

Work done this run:
- 4 ClickHouse MCP return-request chunks (`cmp_returns_20261102_20261109/..1116/..1123/..1130.json`,
  7-day windows per `build_complaints.py`'s documented query) - closed the "returns pull covers through
  yesterday" gate (now 2026-08-26..2026-11-30).
- `build_eod_auto.py` - advanced the EOD tab to T-2 (2026-11-28).
- `build_complaints.py`, `build_rca_wrongmed/inputs/extra/rca/export/trend.py`, `build_item_missing_tags.py`
  (needed `pandas`/`openpyxl`, missing on `python3`'s actual interpreter - `python3 -m pip install` fixed it
  for this container), `build_swap.py`, `swap_view_spec.py`, `build_monthly.py`, `cmp_view_spec.py`,
  `archive_exports.py`, `sanity_check.py --soft`, `build_html.py` - all ran clean, no REST needed. Advanced
  complaints/WFR/damage/swap-baseline exports through 2026-11-29, RCA/swap exports through T-2 (2026-11-28).
- Full test suite run: `test_wh_comment_classifier` 99/99, `test_rca` 17/17, `test_rca_trend`,
  `test_view_js.js` wfr/damage/swap (0 diffs each), `test_gsheet_upsert.js`, `check_view_from_export.py`
  (0 mismatches) all clean.
- **New, not a regression from this run**: `test_monthly_js.js` now shows 7 cell diffs for the current
  partial month ("Nov 1-29") only - e.g. complaints 747 (JS formula/spec evaluator, reading the archive +
  export "Live/History/Dropped" tagging) vs 722 (Python `cmp_monthly.json`). Traced to 29 archived WFR rows
  in November that are inside the window but no longer in the current `cmp_wfr_export.json` ("Dropped" -
  their final return reason changed after being archived, e.g. a late re-submission as "No longer needed").
  The Python side (`build_monthly.py`) correctly reads only the live export, but the Google-Sheet-side
  formula/spec evaluator (`monthlyFormulas_`/`monthlyEval_` in `gsheet/Code.gs`) appears to not be excluding
  all "Dropped" rows from the live month's count. Needs an interactive session to fix `Code.gs` - did not
  attempt it here (out of scope for a lean daily data refresh, and risk of a wrong fix without being able to
  test the live Sheet). Flagging for the owner; not a gate so it did not block this push.
- `test_complaints.py` (1 failure) and `test_wfr_rca.py` (3 failures) still fail - both are direct, known
  consequences of the two structural backlogs below (18 damage photos unread; 38 WFR root-cause complaints
  with "Inputs pending"), not new regressions.

Gates still red, same 3 structural causes as every recent run:

## 1. Zoho Desk REST credentials missing (`pipeline/.zoho.env`)

Still absent. Blocks the full-backlog WH-comment recheck and all the REST-only pulls listed above. Not
needed this run since the backlog was already current; will become a hard blocker again as soon as new
tickets accumulate past T-2 without a cached verdict on a day nobody runs this interactively.

## 2. cdn.platinumrx.in not in this environment's network allowlist

Re-confirmed this run (`curl` to `https://cdn.platinumrx.in/` -> `CONNECT tunnel failed, response 403`).
Blocks: 21 damage-tab complaint rows "Photo not read yet", 6 RCA-tab orders "Photo not read yet", and the
WFR root-cause cuts that need a photo read before they can classify (part of the 37 "Inputs pending" rows).
An unattended run cannot approve `update_environment` live - needs the owner to add the host once from an
interactive session.

## 3. RCA item-missing tags: pack-mapping workbook not in this container

`~/Downloads/Pack Quantity & Base Value Changes*.xlsx` still does not exist in this container, so 13 orders
stay "Tags pending" in the T-2 window (part of the same 37 "Inputs pending" complaints). Manual-pull input
per CLAUDE.md, not something a session can regenerate itself.

## For the owner

Same asks as every recent run - all one-time or few-minute actions in an interactive session:
1. **Zoho REST**: a persistence mechanism for `pipeline/.zoho.env`, or periodic interactive runs to close the
   REST-only backlog before it becomes a hard blocker.
2. **Network**: approve the `cdn.platinumrx.in` allowlist prompt once interactively (or add the host directly
   in environment settings) - fixes every photo-read backlog permanently.
3. The pack-mapping workbook needs to live somewhere this container can read it.
4. **New this run**: `Code.gs`'s month-table formula/spec evaluator over-counts the current partial month by
   not excluding some "Dropped" archive rows - see the `test_monthly_js.js` diff above. Worth a look next time
   someone is in an interactive session with the Sheet open to verify a fix live.

This routine is otherwise healthy and self-closing every other gate - these structural asks are worth
prioritizing since they've now recurred for a week+.
