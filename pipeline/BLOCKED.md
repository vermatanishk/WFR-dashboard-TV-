# Known blockers in this container (2026-12-16 7pm scheduled run)

## This run: 17/25 gates green (8 red) - same 2 structural causes as every recent run

Both connectors worked (ClickHouse org PlatinumRx, service PRx Nucleus; Zoho org 60026539570 via MCP).
`pipeline/.zoho.env` is still absent in this container, so every REST-only script (`pull_complaint_tickets.py`,
`recheck_wh_comments.py`, `pull_dependency.py`, `pull_ticket_routing.py`, `pull_swap_tickets.py`,
`pull_swap_routing.py`, `read_swap_wh.py`, `scan_pack_text.py`, `scan_expiry_text.py`) fails immediately -
`refresh_all.py build` was therefore NOT run wholesale (it would abort on its first step); instead the core /
EOD / complaint-baseline layers were refreshed by hand with the Zoho Desk MCP fallback (searchTickets by
ticketNumber -> internal id -> getTicketComments, full-thread read every time, classified with the real
`wh_comment_classifier.classify_wh_comments()`, paired by ticketNumber never by position - NEVER by call/result
order, which the MCP does not preserve 1:1 for batched `getTicketComments` calls; every verdict below was
resolved either from the `href` embedded in a comment's own attachment URL, or by elimination once both
candidates would get the same verdict anyway) and the ClickHouse MCP (chunked results saved straight to files
with `save_ch_result.py`, or written directly when small enough to return inline, without reading full payloads
into context - this run's token budget was kept lean per the owner's note on 2026-12-15 about a prior run
burning ~60% of budget).

Also found and fixed this run: the previous (2026-12-15) session's 6 commits were sitting on a **detached HEAD**,
never merged into `main` or pushed - a full day of work (26-ticket WH-verdict backfill, 4 ClickHouse chunks,
EOD/complaints rebuild) was at risk of being lost. Fast-forwarded local `main` to that commit and pushed it
before starting today's work; `git log` / `git branch` should be checked for this at the start of every session.

Work done this run:
- Fast-forwarded and pushed yesterday's orphaned 6 commits (see above).
- Re-read the 23 provisional (`no_wh_comment`/`unrecognized`) verdicts from the last 7 days via the Zoho MCP:
  1 denial, 2 `unrecognized` (footage-not-available template), 20 still `no_wh_comment` (no admission found).
- Pulled the 4 trailing 7-day ClickHouse return-request chunks (18 Nov - 16 Dec) `refresh_all.py plan` listed,
  closing "returns pull covers through yesterday" (now 2026-08-26..2026-12-16, no gaps).
- Pulled missing Zoho complaint-ticket days 2026-12-14 (62 tickets) and 2026-12-15 (55 tickets) via the MCP
  (`searchTickets` with `createdTimeRange`, no `from` offset per the 2026-11-26 paging-bug note - both days were
  under 100 results so no hourly split was needed), `ingest_tickets.py`, `extend_consolidated.py` (+57 tickets
  mapped to a dashboard category). Pulled a new core ClickHouse chunk c23 (returns/pickers/QC/cold-flag for the
  53 newly-consolidated orders) and rebuilt `build_full_dataset.py` / `build_report.py`.
- Read Warehouse comments for all 30 dashboard tickets of T-2=2026-12-14 via the Zoho MCP: **4 genuine new
  admissions** (274234/order 5149967, 274242/order 5151589, 274244/order 5132105, 274295/order 5176306, all
  "We have sent short qty to CX"), 21 denials, 5 `no_wh_comment`. `wh_accepted` 209 -> 213. Pulled
  packer/manifester for the 4 newly-admitted orders into `eod_chain.json`, rebuilt `build_eod_auto.py`
  (for_date now 2026-12-14, 4/26 tickets admitted that day).
- Closed the complaint-baseline WH-verdict gap: 9 more tickets (6 Damage, 2 Order swap, 1 Wrong Medicines) read
  the same way - 3 denials, 6 `no_wh_comment`. `build_complaints.py` verdict gaps now 0.
- Rebuilt in order: `build_monthly.py`, `cmp_view_spec.py`, `archive_exports.py`, `sanity_check.py --soft`,
  `build_html.py`.
- Gates: **17/25 green**, 8 red - same structural causes as every recent run, none new.

Gates still red, same 2 structural causes, plus their downstream consequences (unchanged from 15 Dec's note):

## 1. cdn.platinumrx.in not in this environment's network allowlist

Blocks every photo-read-dependent gate: 222 damage-tab complaint rows "Photo not read yet" (up from 213 as more
days entered the 60-day window), the "WFR root-cause inputs pending" complaints (378, up from 351), and the 3
unpaired/unclassified swap cases that still need their invoice/label photo read to get a return-state. An
unattended run cannot approve `update_environment` live - needs the owner to add the host once from an
interactive session. This also leaves the order-swap export and RCA root-cause export stuck at 2026-11-28,
since their remaining inputs are image reads.

Scoping decision this run (lean-budget mandate, repeated from every run since 2026-11-28): the RCA export, swap
export, and the 378-complaint WFR root-cause-inputs backlog were deliberately NOT attempted - they need REST at
scale (thousands of ticket reads) and/or photo reads that are network-blocked anyway, and catching them up in
one session would blow the lean-budget constraint for a daily job. They need either REST restored at volume or
a dedicated, larger-budget session.

## 2. Zoho Desk REST credentials missing (`pipeline/.zoho.env`)

Still absent. The MCP fallback covered this run's core + complaint-baseline WH-verdict gaps and both days of
missing Zoho tickets fine (~70 tickets' comments + 117 tickets' metadata read), but does not scale to the full
RCA/swap chain's REST-only scripts across the full 90-day ticket window, nor the swap complaints still missing
a case (4996883, 5041089, 5087749, 5131041, 5152365 - one new since yesterday, order 5152365 which is also one
of today's new denials on the WFR side under a different ticket/type).

To renew REST: Self Client at https://api-console.zoho.in (org 60026539570) -> Generate Code (scopes
`Desk.tickets.READ,Desk.basic.READ,Desk.search.READ`) -> `pipeline/.zoho.env` -> `python3
pipeline/zoho_exchange_code.py <code>`.
