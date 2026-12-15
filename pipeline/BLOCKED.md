# Known blockers in this container (2026-12-15 7pm scheduled run)

## This run: 17/25 gates green (8 red) - same 2 structural causes as every recent run

Both connectors worked (ClickHouse org PlatinumRx, service PRx Nucleus; Zoho org 60026539570 via MCP).
`pipeline/.zoho.env` is still absent in this container, so every REST-only script (`pull_complaint_tickets.py`,
`recheck_wh_comments.py`, `pull_dependency.py`, `pull_ticket_routing.py`, `pull_swap_tickets.py`,
`pull_swap_routing.py`, `read_swap_wh.py`, `scan_pack_text.py`, `scan_expiry_text.py`) fails immediately -
`refresh_all.py build` was therefore NOT run wholesale (it would abort on its first step); instead the core /
EOD / complaint-baseline layers were refreshed by hand with the Zoho Desk MCP fallback (searchTickets by
ticketNumber -> internal id -> getTicketComments, full-thread read every time, classified with the real
`wh_comment_classifier.classify_wh_comments()`, paired by ticketNumber never by position) and the ClickHouse
MCP (chunked results saved straight to files, copied into `zoho_raw90/` without reading the full payload into
context - this run's token budget was kept lean per the owner's note on 2026-12-15 about a prior run burning
~60% of budget).

Work done this run:
- Closed the core WH-verdict gap: 26 tickets past T-2 (all from 2026-12-13) read via the Zoho Desk MCP and
  classified. One genuine new admission: ticket 274108 / order 5130076 ("We have sent proper short qty to CX")
  - `wh_accepted` 207 -> 209. Packer/manifester for that order pulled from `marketplace_order_status_log` and
    added to `zoho_raw90/eod_chain.json`.
- Closed the complaint-baseline WH-verdict gap: 10 more tickets (`Verdict not read (gap)` rows) read and
  classified the same way.
- ClickHouse: pulled the 4 trailing 7-day return-request chunks (17 Nov - 15 Dec) that `refresh_all.py plan`
  listed, closing "returns pull covers through yesterday" (2026-08-26..2026-12-15, no gaps). Also re-pulled
  delivered-order daily counts for 4-15 Dec (month table), closing that gate.
- Rebuilt in order: `build_full_dataset.py`, `build_report.py`, `build_eod_auto.py` (T-2 = 2026-12-13),
  `build_complaints.py` (baseline window now reaches 2026-12-14), `build_monthly.py`, `cmp_view_spec.py`,
  `archive_exports.py`, `sanity_check.py --soft`, `build_html.py`.
- Gates: **17/25 green**, 8 red - same structural causes as every recent run, none new.

Gates still red, same 2 structural causes, plus their downstream consequences (unchanged from 14 Dec's note):

## 1. cdn.platinumrx.in not in this environment's network allowlist

Blocks every photo-read-dependent gate: 213 damage-tab complaint rows "Photo not read yet" (up from 199 as
more days entered the 60-day window), the "WFR root-cause inputs pending" complaints (351, up from 350), and
the 3 unpaired/unclassified swap cases that still need their invoice/label photo read to get a return-state.
An unattended run cannot approve `update_environment` live - needs the owner to add the host once from an
interactive session. This also leaves the order-swap export and RCA root-cause export stuck at 2026-11-28,
since their remaining inputs are image reads.

Scoping decision this run (lean-budget mandate): the RCA export, swap export, and the 351-complaint WFR
root-cause-inputs backlog were deliberately NOT attempted - they need REST at scale (thousands of ticket
reads) and/or photo reads that are network-blocked anyway, and catching them up in one session would blow
the lean-budget constraint for a daily job. This continues the pattern of every run since they went stale on
2026-11-28; they need either REST restored at volume or a dedicated, larger-budget session.

## 2. Zoho Desk REST credentials missing (`pipeline/.zoho.env`)

Still absent. The MCP fallback covered this run's core + complaint-baseline WH-verdict gaps fine (36 tickets
total), but does not scale to the full RCA/swap chain's REST-only scripts across the full 90-day ticket
window, nor the swap complaints still missing a case (4996883, 5041089, 5087749, 5131041 - one new since
yesterday).

To renew REST: Self Client at https://api-console.zoho.in (org 60026539570) -> Generate Code (scopes
`Desk.tickets.READ,Desk.basic.READ,Desk.search.READ`) -> `pipeline/.zoho.env` -> `python3
pipeline/zoho_exchange_code.py <code>`.
