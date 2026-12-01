# WFR (Wrong Fulfillment / Mis-shipment) Dashboard — Project Context

Read this before doing anything in this repo. It exists so a fresh Claude Code
session doesn't need to be re-briefed every run.

## What this is

A daily-refreshing ops dashboard for PlatinumRX warehouses, consolidating
**mis-shipment tickets** (wrong item, missing/short qty, expired, damaged,
switched order) across all warehouses, with a specific focus on: which
mistakes the warehouse **accepted** (admitted fault) vs. which were resolved
as **benefit of doubt (BOD)** to the customer without a confirmed WH-fault
admission.

Live output: `index.html` at repo root, served by Vercel at whatever domain
is linked to `vermatanishk/WFR-dashboard-TV-` (auto-deploys on push to
`main` — no CI config needed, just Vercel's git integration).

## How this repo gets refreshed — READ THIS FIRST

**There is no cron job, scheduled task, or GitHub Action.** The "routine" is
a Claude Code session (this kind of session) that periodically:
1. Pulls fresh data from Zoho Desk + ClickHouse via MCP.
2. Runs the pipeline scripts below.
3. Commits progress in checkpointed `WIP: ...` commits (data pulls are
   chunked/rate-limited, so commit after each stage rather than losing work).
4. Finishes with a `Refresh <date> <time> IST` commit and pushes to `main`.

If asked to "run the daily refresh" / "refresh the dashboard", that means:
re-pull the data, re-run the pipeline (see order below), rebuild the HTML,
commit incrementally, push. Check git log for the most recent refresh commit
to know how stale the current data is before starting.

## DAILY 7 pm REFRESH = EVERY LAYER (owner, 2026-11-06 - never stop at the old tabs)
The refresh is not done until `python3 pipeline/refresh_all.py gates` prints "all gates green". Gates cover: core data, ClickHouse return pull
(through yesterday, no gaps), Zoho complaint tickets, complaint export / views / Summary (same last day), Warehouse verdict gaps = 0,
damage photos read (last 30 days), Order swap export, RCA export, index.html. Everything is INCREMENTAL:
1. `python3 pipeline/refresh_all.py plan` -> prints the ClickHouse chunks to pull today (7-day files, trailing 28 days + anything not yet
   covered; the whole 60-day window on Sundays) and the gate status. Pull each chunk with the query in the `build_complaints.py` docstring
   (ClickHouse MCP, results >100k chars are auto-saved to a file - copy it to `pipeline/zoho_raw90/cmp_returns_<A>_<B>.json`; the MCP rejects
   results over ~390 KB, hence 7-day chunks; today is never pulled).
2. Core steps (the numbered pipeline below, steps 1-7) as before.
3. `python3 pipeline/refresh_all.py build` -> Zoho complaint tickets (last 3 days), complaint baseline, Warehouse comments, views / specs / Summary,
   build_html, all tests. Stops on the first failure.
4. Session-only steps the script cannot do: (a) damage photos - orders listed by `refresh_all.py gates` as "Photo not read yet": pull their return-item
   image URLs (ClickHouse), `damage_images.py sheets`, READ every sheet, `damage_images.py merge`, rebuild; (b) Order swap: `pull_swap_tickets.py`,
   `pull_swap_routing.py`, ClickHouse swap pulls, `read_swap_wh.py`, `build_swap.py`, `swap_view_spec.py`; (c) RCA columns of the WFR funnel: the RCA
   daily refresh checklist below (`build_rca_export.py` must be re-run so `rca_export.json` reaches yesterday - 2).
5. `python3 pipeline/refresh_all.py gates` must be green, then commit + `git fetch && git merge origin/main && git push` (Vercel redeploys; the
   Google Sheet reads the exports from GitHub raw at 07:00 IST and on Refresh). If a gate cannot be made green, say which in the commit message - do not push silently stale tabs.

## Data sources (via MCP)

1. **Zoho Desk** — ticket-level: `Ticket Id`, `Order ID`, `Created Time`,
   `Dispositions`/`Sub-disposition`, `Status`, `Team`, comment threads.
2. **ClickHouse `prx_prod_db`**:
   - `marketplace_return_request` / `marketplace_return_items` — used only to
     know **whether a return record exists at all** (drives `no_return_record`
     vs. everything else) and the customer-stated `reason`. The request-level
     `remark` field is read from here but is **never used to decide
     wh_accepted/bod/considered_bod** — see "Core classification logic" below
     for why.
   - Scan logs (picker `scanned_by_user_id` + pick counts, QC checker) for
     personnel attribution.
   - `marketplace_orders` — warehouse_id → location. **Join on `order_id`,
     NOT `id`** — these two columns diverge and joining on the wrong one
     silently returns wrong/Unknown locations for most orders (this broke
     every location in the EOD tab until 2026-08-01 — see the note in
     `pipeline/build_eod.py`).
   - `mdm_master_drug_data` / `marketplace_order_item_batches` — cold-chain
     flag per order.

## Core classification logic (the heart of the project)

Full detail: [Mis-shipment_Dashboard_Requirements.md](Mis-shipment_Dashboard_Requirements.md),
[pipeline/category_mapping.py](pipeline/category_mapping.py).

**Category** — raw messy Zoho `Sub-disposition` text → one of 5 canonical
categories via `CATEGORY_MAP` (Missing/Wrong Qty, Wrong Medicines, Expiry
Issue, Damaged/Defective, Switch Orders). Extend the dict when new free-text
variants show up.

**Resolution** (per order with a ClickHouse return record) is decided
**entirely by the Warehouse team's own Zoho comment — never the ClickHouse
remark.** This was a major fix (2026-09-21, hardened further on the same
day to remove the remark fallback outright) — see "Warehouse-comment
classifier" below for why the remark can't be trusted at all, even as a
fallback. Logic in `classify()`
([pipeline/build_full_dataset.py](pipeline/build_full_dataset.py)):
1. If `wh_text_check.json` has an `admitted` verdict for this ticket →
   `wh_accepted`, full stop.
2. If it has a `denied` verdict → `bod`, full stop.
3. Anything else — no cache entry yet, `no_wh_comment` (nobody from
   Warehouse ever commented), or `unrecognized` (WH commented but it matched
   neither the admission nor denial pattern) — is `considered_bod`:
   **defaults to BOD but tracked separately** as unconfirmed, never folded
   into `bod`, and **never resolved by looking at the ClickHouse remark**.
- `no_return_record` — no return row at all, excluded from the refund total.

The ClickHouse `remark` field is not read anywhere in this decision. A
`considered_bod` ticket is unconfirmed on purpose — the fix is to backfill
its WH-comment verdict (see below), not to fall back to the remark.

By construction: `wh_accepted + bod + considered_bod == total returns
issued` — this is checked explicitly (`reconciles` flag in
`pipeline/build_report.py`). If it's ever `False`, something in the
classification logic broke — investigate before shipping a refresh.

### Warehouse-comment classifier (the real source of truth)

[pipeline/wh_comment_classifier.py](pipeline/wh_comment_classifier.py) reads
a ticket's Warehouse-role ("roleName" starting with "Warehouse") Zoho
comments and returns a verdict: `admitted` (genuine first-person fault
admission, e.g. "we have sent wrong sku/short qty to Cx"), `denied` (the
stock-denial template, "We have sent proper medicine to Cx", plus expiry/
cold-chain/batch variants), `no_wh_comment` (nobody from Warehouse ever
commented), or `unrecognized` (WH commented but it's neither template —
footage-not-found, a duplicate-ticket note, etc. — flagged for manual
review, never guessed). Test fixtures for every known trap case (a request
for evidence containing an admission-looking substring, a denial-then-
later-admission thread, batch-disclaim notes, etc.) live in
[pipeline/test_wh_comment_classifier.py](pipeline/test_wh_comment_classifier.py)
— run it after touching either phrase table; every fixture must pass.

**Why this exists, and why there's no remark fallback at all**: investigating
a user report on 2026-09-21, live-checking real `wh_accepted` tickets that
had never been manually spot-checked found ~80% were actually explicit
Warehouse denials (several with the support L2 agent's own note literally
reading "BOD Issued to Customer" right below the denial) that the
ClickHouse-remark-based logic was still crediting to the warehouse. The
remark field tracks "was this refunded," not "whose fault was it" — the
first fix made the WH comment win on conflict, but the remark was still
used as a *fallback* for tickets not yet backfilled, which meant the exact
same failure mode (remark disagrees with reality) was still live for every
uncached ticket. The remark was therefore removed from `classify()`
entirely, same day — a ticket with no WH-comment verdict yet is
`considered_bod` (openly unconfirmed), never silently resolved off the
remark. This makes `wh_accepted`/`bod` **only as complete as the backfill
coverage below**, by design — an honest smaller number beats a larger one
that's silently wrong for every uncovered ticket.

**`pipeline/zoho_raw90/wh_text_check.json`** stores the verdict per
ticket_id: `{"verdict", "evidence", "reason", "order_id", "admitted"}` (the
last one is a legacy bool kept for older tooling). Grows incrementally —
never re-checks a `ticket_id` already present. As of 2026-09-21 the entire
`wh_accepted` bucket (207/207 tickets that were `wh_accepted` at the start
of that backfill) has been live-checked; the `bod`/`considered_bod`
population is still only partially covered (check the cache's entry count
against total tickets with a return record before treating a refresh's
`bod`/`considered_bod` split as final — see caveats below).
**If asked to keep backfilling**: pull the ticket's internal Zoho `id` via
`searchTickets` (batch `ticketNumber` values, up to ~15-20 per call — the
`ticket_id` in our data is Zoho's short `ticketNumber`, NOT the internal
`id` `getTicketComments` needs), fetch its comments, run
`classify_wh_comments()`, append to the cache with the schema above.
Re-run `build_full_dataset.py` after any batch to pick it up.

**EOD tab** (`pipeline/build_eod.py`) is separate and stricter: T-2 tickets
only (2-day lag so WH has time to comment), classified purely by whether a
Warehouse-role Zoho comment contains a genuine admission phrase (e.g. "we
have sent short qty to Cx") vs. a denial template ("We have sent proper
medicine to Cx"). Read the full comment thread before classifying — the
file's dated run-notes document real near-misses (denial-looking text that's
actually neutral, admissions followed by unrelated later BOD notes, etc.).

**Always sync EOD's verdicts into `wh_text_check.json` too** (found missing
on 2026-09-23, backfilled retroactively for one date as a fix). `data_eod.json`
is overwritten fresh each run with only that day's T-2 tickets - the WH-comment
read done for every EOD ticket is real, verified work, but if it's never
copied into `wh_text_check.json` it (a) never benefits Tab 1's numbers, so a
ticket can show a confirmed EOD admission while Tab 1 still shows it
uncached, and (b) gets silently lost the next day when `data_eod.json` is
overwritten. After running `build_eod.py`, add each of that run's tickets to
`wh_text_check.json` too (`admitted` if `wh_accepted_text` is true, `denied`
if it has a comment that isn't an admission, `no_wh_comment` if
`wh_comment` is null) - skip a `ticket_id` already present, same
never-recheck rule as everywhere else.

**Backfill pitfalls (found 2026-10-09 reconciling Tab 1 against 54 days of
EOD history from git; each checked against live Zoho threads):**
- **`no_wh_comment` and `unrecognized` are provisional, not final.** A ticket
  read before WH commented is cached `no_wh_comment` and the "never re-check"
  rule then freezes it. In the EOD overlap, EOD's read disagreed with 33 of
  246 cached `no_wh_comment` verdicts (13%); the 7 where EOD saw an admission
  were re-read in Zoho - 6 real admissions, 1 EOD error (251554). Only `admitted` and
  `denied` are safe to skip on later runs; re-read the other two until the
  ticket is past T-2, and never cache a verdict for a ticket younger than T-2.
- **Pair comments to tickets by `ticketNumber`, never by position.**
  `searchTickets` does NOT return rows in the order of the `ticketNumber`
  list you pass. The 2026-08-17 batch attached evidence text to the wrong
  tickets (253162 and 255197 cached as `admitted` with 253385's admission;
  253385 cached `denied`; 253278 and 257980/257982 also crossed). The EOD
  history has the same failure (253278, 251554 recorded a WH comment that
  doesn't exist on the ticket). A cheap audit: any cached `evidence` that
  differs from the same ticket's EOD `wh_comment` is suspect.
- **Sync EOD verdicts for every run, not one date** (the 2026-09-23 sync only
  covered one date; ~450 EOD-read tickets from 26 Jul - 20 Sep are still
  uncached). Spot-check EOD admissions against the thread before syncing.
- **Tickets with a multi-order or placeholder Order ID never reach Tab 1.**
  `parse_order_id()` drops 82 of 2,460 pulled tickets (e.g. `'3534357 ,
  3781006'`, `N/A`, empty); EOD counts them. Known, deliberate, but it means
  Tab 1 can sit a few admissions below EOD.
- **Day buckets differ:** Tab 1 / macro table bucket by UTC date of
  `created_time`; EOD uses the IST calendar day. A ticket created after
  18:30 UTC lands on different days in the two tabs.

**A confirmed WH admission can still show 0 on Tab 1 if ClickHouse has no
`marketplace_return_request` row for that order yet** - `classify()`
returns `no_return_record` as soon as there's no return row, before it ever
looks at `wh_text_check.json`. This is by design (the `reconciles` invariant
only covers tickets with an actual return/refund on file), not a bug in the
WH-comment logic - but it means a same-day admission can lag behind on Tab 1
by however long ClickHouse takes to ingest the return request, even once
the ticket is correctly cached. If a user reports "X clearly has a WH
admission but Tab 1 shows 0/considered_bod", check `no_return_record` here
before assuming the classifier or cache is wrong.

## Pipeline execution order

1. Pull/refresh raw data into `pipeline/zoho_raw90/` (Zoho tickets, ClickHouse
   returns/pickers/QC chunks, cold-chain flags, user↔warehouse map).
2. `pipeline/build_full_dataset.py` — joins everything, classifies every
   ticket, writes `data.json` (per-ticket detail), `personnel.json`
   (per-warehouse picker/QC leaderboards, sorted by error **rate** not raw
   count), `trend.json` (daily raised-vs-accepted series).
3. `pipeline/build_report.py` — aggregates `data.json` → `aggregates.json`
   (Tab 1/Tab 2 rollups) + `pipeline/wfr_daily_report.csv` (downloadable).
4. `pipeline/build_eod.py` — separate T-2 text-admission tab → `data_eod.json`.
5. `pipeline/build_macro_trend.py` — Tab 1's unfiltered macro trend table
   (Delivered Orders / Return Requested / WH Accepted by category) →
   `macro_trend.json`. **Capped at T-2** (IST date of `data.json`
   `generated_at` minus 2 days, same as the EOD tab) because WH needs ~2 days
   to comment - newer days would show a structurally low WH Accepted. The rest
   of Tab 1 (tiles, charts, ticket list) is not capped, so those totals can
   exceed this table's by `excluded_tickets` (stored in the JSON). Reads delivered-order counts from
   `pipeline/zoho_raw90/ch_delivered_daily.json` (a ClickHouse
   `marketplace_order_status_log` pull, `current_status_id = 70` — see the
   query in the script's docstring) — re-run that query and overwrite the
   file when its date range goes stale.
6. RFD adherence pipeline (see below) → `pipeline/rfd_weekly.json`.
7. `pipeline/build_html.py` — substitutes all the JSON files into
   `pipeline/dashboard.html`'s `__X_JSON__` placeholders, writes
   `pipeline/dashboard_built.html`, copies it to repo-root `index.html`.
8. Commit + push.

> Decisions, data traps and open items for the RCA layer: [RCA_Learnings_and_Decisions.md](RCA_Learnings_and_Decisions.md).
> Photo-read scope (owner, 2026-10-15): read ALL images, in monthly batches, last **60 days** only.

## RCA layer (added 2026-10-14) — Tab 6 "RCA" and Tab 7 "RCA view"

Per raised ticket: *how the warehouse investigated* (funnel) and *why it happened* (RCA).
Run after step 2, before `build_html.py`:
1. `python3 pipeline/pull_dependency.py` — Zoho `Dependency` custom field (`cf_dependency`) per
   ticket → `zoho_raw90/ticket_dependency.json`. Auth is `pipeline/zoho_auth.py`: credentials in
   `pipeline/.zoho.env` (gitignored; Vercel auto-deploys this repo so secrets must never be committed),
   the 1h access token auto-refreshes into `pipeline/.zoho_token.json`. **Fallback**: if the REST path
   fails, use the Zoho Desk MCP (`searchTickets` by ticketNumber → `cf.cf_dependency`) and write the same
   cache. Incremental; nulls re-fetched until the ticket is 3 days old. `Attribution` is NOT an outcome.
2. Save ClickHouse pulls via MCP (`order_id` never `id`, CDC-dedupe `LIMIT 1 BY id`, drop
   `_peerdb_is_deleted`; do NOT filter `is_active`, it is 0): `rca_expiry_raw.jsonl` (query in the
   `build_rca_inputs.py` docstring) and `rca_return_images_raw.jsonl` (return items, skip reason `RTO`;
   `image_urls` are public `cdn.platinumrx.in` URLs, 1-3 per return item; return-item `drug_code` is the
   ORDERED SKU).
3. `python3 pipeline/rca_images.py` downloads/dedupes images (gitignored `rca_images/`) and writes
   `rca_image_pending.json`. **Read every pending image with vision** (a montage of 2 per sheet works) and
   append to `rca_image_check.json` (schema in the script docstring: unreadable = null, never inferred;
   personal data on invoices/labels is never stored). Key results by the exact `hash` from the pending list.
4. Wrong medicine: save `rca_wrongmed_raw.jsonl` via the ClickHouse MCP (ordered name + bin from
   `mdm_drug_warehouse_locations` at the order's warehouse, best catalog candidate for each received brand;
   query shape in `build_rca_wrongmed.py` docstring), then `python3 pipeline/build_rca_wrongmed.py`. Only the
   received SKU NAME is required; the catalog candidate must be verified from the name read before a bin
   relation is computed (else `candidate_unverified`).
5. `python3 pipeline/build_rca_inputs.py` → `rca_expiry.json`; `python3 pipeline/build_rca.py` → `rca.json`
   (fails loudly if the funnel does not reconcile; T-2 capped).
6. `python3 pipeline/build_rca_trend.py` -> `rca_trend.json` + `rca_view_spec.json` (run AFTER step 7 below, it reads
   `rca_export.json`): Tab 7 "RCA view", the day-wise table (same pattern and
   T-2 cap as the Everything tab's macro table; cells are "count | % of parent row"; photo-derived rows count
   only photo-read tickets and carry a coverage row). Run before `build_html.py`.
6b. `python3 pipeline/build_item_missing_tags.py` (after `build_rca.py`, BEFORE the export): item-missing deep dive (pack qty confusion: inward unit mismatch / catalog-MDM pack definition / customer end; counting error: confirmed / by elimination; SKU not identified). Inputs are manual pulls saved under `zoho_raw90/`: `rca_item_missing_orders.json` (order -> complained SKU code), `rca_item_missing_sku.json` (pack mapping workbook Single/Pack + current MDM pack qty), `rca_item_missing_inward_sig.json` (GRN rows whose qty = pack size x open PO qty, from `mdm_grn_po_deltas`). Orders not covered by the latest pull show as **Tags pending** in the view - re-run the pulls, never guess. Owner rule: partial short quantity = ITEM missing (single or pack SKU); SKU missing = zero units sent.
7. `python3 pipeline/build_rca_export.py` -> `rca_export.json`: order/ticket-level rows (one per order). **Run it before
   step 6**: the RCA view is a pure function of this export (declarative layout in `rca_view_spec.py`), evaluated
   in Python for the website and in Apps Script (`pipeline/gsheet/Code.gs`, see `gsheet/README.md`) for the live
   Google Sheet, whose "Raw data" tab it reads and whose "RCA view" tab it builds. Commit and push `rca_export.json`,
   `rca_trend.json`, `rca_view_spec.json` with the refresh. The repo is public: no names / phones / WH comment text
   in the export, only IDs.
**Three macro buckets (owner, 2026-10-15)**: (1) the investigation funnel, (2) the raised-why tree, (3) the **return
request** state (Raised / Cancelled / Not raised) - a primary measure per order and a **global selector** on the view
(`rca_trend.json` = All, `by_return` = one full table per state; Tab 7 dropdown; the sheet's "RCA view" B1 dropdown,
which works from the Raw data tab + hidden "Spec" tab because simple triggers cannot fetch URLs). The return-state rows
that used to sit under "No decision" are gone. Every photo split is read + not read yet + **not available**; "not
available" = no return request, so no complaint photo exists. Expiry "batch/expiry differs from allocation" splits into
received item expired / not expired / expiry not legible.
**Cascade rule (owner, 2026-10-15)**: every deep dive sits directly below its parent metric, indented one level per step; `rca_view_spec._cascade()` re-orders depth-first and derives `indent` + the `↳` prefix from the parent chain - never hand-type spaces or append a child out of order.
Tests: `test_wh_comment_classifier.py` (incl. investigation sub-reasons), `test_rca.py`, `test_rca_trend.py` (13 additive
groups x All + 3 return states; the 3 return states add up to All for every row), `check_view_from_export.py`
(independent hand-written predicates, every cell of every variant) and `node pipeline/test_view_js.js` (Apps Script
evaluator vs `rca_trend.json`, every cell of every variant). Run all after touching the export or the layout. RCA counts are **unique per order, first ticket wins** -
the same rule as the dashboard's `dedupeByOrder()` / "Total issues raised (unique per order)" tile.

Rules decided with the owner: the funnel is by OUTCOME — Accepted / Rejected / No decision (+ "Not yet
read" = no WH verdict cached, a coverage gap kept separate). `Dependency` is NOT a funnel stage (agents
remove it later; shown informationally). No decision is broken down first-match-wins: footage not
available, batch-not-from-our-inventory claim, CX image not clear (WH said so OR every image on the
return was unreadable to us), dependency not marked (Dependency != Warehouse), then return-not-received,
other WH note, no WH comment. Bin links are attributed as **picking error only** (same bin = strong, same
rack = supporting, same zone+vertical = weak; no "layout error" label; zone `UN` is never a bin). Expiry:
shelf life at **delivery** (status 70), day-1 expiry = end of that month, `<3m` vs `>=3m`; where the
allocation has ≥3 months the next check is the image batch/expiry vs invoice. Image-derived verdicts are
capped at `likely`; no per-field accuracy figure exists yet.

Findings worth knowing (first full read, 2026-10-14, 39 expiry tickets with images): 15 show a received
item whose printed expiry is already before delivery although the allocation looked fine; in 10 the
printed batch differs from the allocated batch and in 7 the batch matches but the stored expiry differs
from the print (stored data vs print). 13 had nothing legible (logo placeholder, corrupted/truncated
uploads, blur). Courier labels in several photos carry a different order id than the ticket.
No-WH-comment tickets (no decision): not agent-markable as Warehouse when another dependency applies,
order COGS < 100 (allocated qty x `zoho_inward_items.rate`, `rca_order_meta.json`), or DocPharma
(warehouse_id 4); otherwise `agent_mistake`.
Owner-confirmed labels live in `pipeline/zoho_raw90/rca_manual_labels.json` (keyed by order_id) and override
the image classifier in `build_rca_wrongmed.py`; owner rule: judge only the SKU in concern (the ordered
return-item SKU), other products in the photo are out of scope. These are the ground truth for any accuracy
measurement of the image reads.
**Re-read provisional WH verdicts every refresh** (`python3 pipeline/recheck_wh_comments.py`): cached
`no_wh_comment` / `unrecognized` are re-read live (and uncached tickets read) before `build_full_dataset.py`;
`admitted`/`denied` are final. Found 2026-10-14: 1,135 of 1,412 provisional/uncached verdicts changed,
e.g. 233123 (admission) and 250676 (denial) were stuck as no_wh_comment. The script stores `subtype`
(footage / batch / image reason) and `wh_texts` per ticket - the no-decision sub-reason is read from EVERY WH
comment, not from the admission/denial evidence (neutral-only threads have none). Owner-confirmed admissions:
MRP mismatch, missing/not-mentioned free item, packer did not remove medicine outside, expiry/excess/wrong
free item sent.
Other branches (`pipeline/build_rca_extra.py` -> `rca_extra.json`, run before `build_rca.py`; inputs saved from
the ClickHouse MCP): Missing/short qty = ONLY the tree's split (SKU missing vs item missing); EVERY ticket falls in exactly one leaf:
return-item quantities first, else the ticket text (`rca_missing_text_kind.json`: empty box / not received / whole line =
SKU missing; partial qty, accessory or short content = item missing), else a flagged default of item missing
(`basis` is kept: return_item / ticket_text / default_no_detail); pick scans are
deliberately NOT used as evidence (owner: a scan can be logged for a pick that never physically happened).
Damaged = cold flag (`is_cold`) +
logistics exception (`shipment_events` ndr_count / ofd_count, `shipment_latest.delivery_attempts`;
`rca_logistics.json`); no logistics exception stays *undetermined*, never WH. Swap = courier label order id
mismatch (image) - no shared AWBs found (`rca_swap.json`). "Order not placed by customer" is deliberately OUT of
scope (owner, 2026-10-14: low volume, not a WFR aspect). MRP/Batch Mismatch is mapped in
`CATEGORY_MAP` ("MRP/Batch Mismatch", "MRP Mismatch"); tickets only exist after the next ticket pull - until then
`rca_mrp_sample_reads.json` holds a hand-read sample. Return status codes: `marketplace_status_master`
(280 cancelledReturn, 231 returnPickupCancelled, 250 ItemQualityCheckAtOurFacility).
Damaged flow (owner, 2026-10-14): 1) cold / non-cold from the drug flag, 2) images are read ONLY for non-cold
(cold = temperature complaint, never image-read; also note drug flag vs complaint reason can disagree - 3 "Issue
with cold storage" tickets sit on drugs flagged non-cold), 3) each complained line gets exactly one classifier
bucket from `pipeline/damaged_buckets.py` (8 buckets; wrong-item-in-photo and logo-only fold into "Image not
relevant"). Read results: `zoho_raw90/rca_damaged_noncold.json`.
Known gaps: ~45% of tickets are "Not yet read"; no structured received-SKU/batch field in Zoho
(`Incorrect Batch received` etc. are always empty); damaged/short-qty/order-swap RCA not built.


### RCA daily refresh checklist (added 2026-10-20 - the RCA tabs were stuck at 13 Oct because this was not part of the data refresh)
The data refresh (steps 1-7 above) does NOT rebuild the RCA layer. After it, run IN THIS ORDER, then rebuild `build_html.py`, run the four tests, commit, fetch/merge, push:
1. `pull_dependency.py`, `recheck_wh_comments.py`, `pull_ticket_routing.py` (Zoho REST).
2. ClickHouse MCP pulls for NEW orders only (window = last 60 days, T-2 cap = pull date - 2): return outcomes (`rca_return_outcome_raw.json`, re-pull since 10 Aug, statuses move), return-item lines (`rca_missing_items_raw.json`) then `update_pickcheck.py`, image URLs (`rca_return_images_raw.jsonl`), expiry rows, wrong-medicine ordered name/bin/order lines (`rca_wrongmed_raw.jsonl`, `rca_order_lines.json`) + catalog candidates, order meta/COGS for agent-mistake orders (`rca_order_meta.json`).
3. `rca_images.py`, then READ every pending image (contact sheets, `merge_reads.py`), classify non-cold damaged lines into `rca_damaged_noncold.json`.
4. Item-missing tags: complained SKU + pack mapping + GRN signature rows -> `rca_item_missing_*.json`; orders not covered show as **Tags pending**.
5. `build_rca_wrongmed.py`, `build_rca_inputs.py`, `build_rca_extra.py`, `build_rca.py`, `build_item_missing_tags.py`, `build_rca_export.py`, `build_rca_trend.py`.
Check `rca_trend.json` `t2_cutoff` equals pull date - 2; photo-not-read and tags-pending must be 0 in the T-2 window.

## RFD (Rate of First Dispatch) adherence — separate sub-project

Full detail: [RFD_Adherence_Logic_Documentation.md](RFD_Adherence_Logic_Documentation.md).

Two independent ClickHouse breach-detection pipelines exist historically
(cutoff/SLA-based "Pipeline A" vs. pharmacy-workflow-based "Pipeline B") with
different breach definitions, warehouse coverage, and even a same-metric-
computed-two-ways bug (15min vs 20min procurement-required threshold) — **do
not compare their numbers directly**. Recent work (see commits `ed904b3`,
`c1285ed`, `cbb1414`) reconciled the dashboard's leaderboard to match the
live "Master FDR Dashboard" definition exactly and standardized on "RFD"
terminology (drop "FDR" everywhere user-facing). If asked to touch RFD logic,
read that doc first — it's easy to silently reintroduce the discrepancies it
documents.

## Known caveats to keep surfacing, not hide

- **`wh_accepted`/`bod` counts are only as reliable as the WH-comment
  backfill coverage** — `classify()` has no remark fallback at all, so any
  ticket without a cached `admitted`/`denied` verdict sits in
  `considered_bod` until it's checked, growing incrementally (check
  `wh_text_check.json`'s entry count against total tickets with a return
  record before treating a refresh's `wh_accepted`/`bod`/`considered_bod`
  split as fully verified). The `wh_accepted` bucket was fully backfilled
  on 2026-09-21; `bod`/`considered_bod` were not — a large `considered_bod`
  count is expected and correct until that backfill catches up, not a bug.
- `considered_bod` is a default-when-ambiguous bucket, not a confirmed
  classification — always show it as its own line, never merge into `bod`.
- Personnel leaderboards should stay **rate-based** (errors / total
  throughput), not raw counts — raw counts unfairly penalize high-volume
  staff. Track the unattributed % explicitly rather than dropping it.
- `Mis-shipment_Dashboard_Requirements.md` is the original spec and is now
  stale in places (it lists the warehouse-location mapping and picker/QC
  ledger as unresolved — both are solved in the current code). Treat it as
  historical context, not current status.

## Order-swap layer (added 2026-10-16) - Google Sheet tab "Order Swap"
Separate from the RCA tabs (which are untouched). Agents filed swaps as Wrong Medicine until the "Order Swap"
sub-disposition existed, so cases come from a TEXT scan. Run order: `pull_swap_tickets.py` (Zoho REST, 60d, IDs only) ->
ClickHouse MCP pulls saved to `zoho_raw90/swap_orders.json` (wh/pincode/courier), `swap_status_raw.txt` (invoice /
carrier-pickup / manifest handler + time, delivered), `swap_return_status.json` -> `read_swap_wh.py` (WH comment verdicts
into `wh_text_check.json`) -> `build_swap.py` (`swap_export.json`) -> `swap_view_spec.py` (`swap_trend.json`,
`swap_view_spec.json`) -> `node pipeline/test_view_js.js swap`. Case = pair (or unpaired order); rules and the MECE
decision order are in the `build_swap.py` docstring. Owner pairs are seeded in `swap_pairs_seed.json`; ticket-text pairs
are added automatically. Handlers are never exported. Logistics = same pincode OR error not attributable to the warehouse.
Unpaired cases are re-checked from the complainant return images (invoice / label order id, `image_pairs` in the seed); unreadable ones stay "Pair not identified". Image sources: ClickHouse return items, and for tickets with no return request the Zoho ticket thread attachments (`/tickets/{id}/threads/{tid}` -> `attachments[].href`, fetched with the REST token).
Routing (`pull_swap_routing.py` -> `swap_ticket_routing.json`, run before `build_swap.py`): investigation uses every ticket of the case (best verdict wins) and routes by Dependency, falling back to ticket TAGS (current + ever, e.g. `blr wh`); "Not routed to WH" is split by the Dependency value that was set instead. Checked on 2026-10-16: Dependency was never Warehouse in any ticket's history and tags are almost always empty, so ~79% not-routed is real, not a data gap.
Sheet: `gsheet/Code.gs` adds tabs "Swap raw data", "Order Swap", hidden "Swap spec" (same refresh + dropdown).

**Routing fix (2026-10-16, RCA funnel):** `build_rca.decide()` now checks whether the Warehouse commented BEFORE looking at Dependency (a non-admission, non-denial WH comment is `other_wh_note`/its sub-reason, never "Dependency not marked" - e.g. 257363). "Dependency not marked" needs NO WH comment AND Dependency never Warehouse in the ticket History AND no warehouse tag (`pull_ticket_routing.py` -> `zoho_raw90/ticket_routing.json`; run it after `recheck_wh_comments.py`, before `build_rca.py`). Effect on the 60-day view: 194 -> 170, agent mistake 12 -> 29, other WH note 4 -> 10.

## Complaint baseline layer (added 2026-10-25) - tabs "WFR funnel", "Order swap", "Order damage", "Summary"
**Why:** the old WFR base was Zoho tickets only, which hid every complaint nobody ticketed (Oct 1-18: ~88% of return requests had no ticket;
~500 damage complaints in 30 days vs ~25 tickets). The baseline is now the UNION of the two sources and every complaint is classified
by whether it got a ticket, whether the Warehouse was asked, and what it was about. Full write-up: RCA_Learnings_and_Decisions.md section 19.
Definitions (do not change without the owner):
- **Complaint = (order, complaint type)**, types: Wrong medicine | Missing/short qty | Expiry | Damage | Order swap | MRP/batch. Non-mis-shipment return
  reasons (No longer needed, Prescription changed, Allergic reaction, Substitutes not needed, Duplicate order ...) are not complaints.
- **Return side = ClickHouse DTO return requests, FINAL reason per (order, drug_code)** - the latest request wins. A customer's first pick
  ("Received Wrong Medicines") is often an abandoned draft re-submitted a minute later as "No longer needed" (orders 4264424, 4305606 ...); using
  any/first reason overstated wrong medicine ~3x.
- **Zoho side = every ticket of every disposition** (`pull_complaint_tickets.py`); sub-disposition -> type via CATEGORY_MAP + the damage variants the
  dashboard never pulled ("Cold storage item delivered warm", "Damaged packaging or container"). Tickets with an unusable Order ID cannot be joined
  (reported, not guessed). Free-text Order ID values are never stored (public repo).
- **One real complaint = one row**: an exact-type ticket (created -30..+60 days of the request) claims the row; otherwise one unclaimed ticket of
  another type may explain it ("filed under another type"); a ticket that explains a request never also becomes a "ticket only" row.
- Cancelled (280/231) and QC-rejected (250 + rejected_for_*) returns are out of scope, shown as their own rows.
- **WH input** per ticketed complaint: accepted / denied / other note / no WH comment / not due (T-2) / gap (must be 0). Verdicts come from
  `wh_text_check.json`; `recheck_wh_comments.py --extra zoho_raw90/cmp_tickets_to_read.json` reads the baseline's tickets that are not in data.json.
- **Order damage tab**: temperature complaints (cold chain, not photo-read) vs physical damage; physical damage is split by the hand-read photo bucket
  (`damage_images.py`: sheets -> read -> merge; window from 2026-09-20; "Photo not read yet" must be ~0). The damage and swap types are NOT in the WFR funnel tab.
- **Summary**: max 8 rows x 3 columns (WFR | Damage | Swap), last 30 days. Swap column = return reason / swap sub-disposition; the Order swap tab itself is
  the unchanged ticket-text-scan case view.
Pipeline (driven by `refresh_all.py`; ClickHouse pulls are saved from the MCP as `zoho_raw90/cmp_returns_<A>_<B>.json`, 7-day chunks, query in the
`build_complaints.py` docstring): `pull_complaint_tickets.py` -> `build_complaints.py` (writes complaints_export.json + cmp_{wfr,damage,swap_baseline}_export.json)
-> `recheck_wh_comments.py --extra ...` -> `build_complaints.py` again -> damage photos (`damage_images.py`) -> `cmp_view_spec.py` (trends, specs, summary)
-> `build_html.py`. Tests (all must pass): `test_complaints.py`, `node pipeline/test_view_js.js wfr|damage|swap`, and live `check_complaints_live.py`.
Google Sheet: `gsheet/Code.gs` adds tabs "WFR funnel", "Order damage", "Summary" (+ raw/spec tabs); re-paste Code.gs once.

**2026-10-26 - one view:** the stand-alone "RCA view" (website Tab 7, sheet tabs "RCA view" / "Raw data" / "Spec") is retired; its root-cause sub-trees live inside the
WFR funnel tab (RCA columns of `complaints_export.json`, fed by `rca_export.json` - keep running the RCA refresh steps so those columns stay current). Website tabs are now
7 WFR funnel | 8 Order swap | 9 Order damage | 10 Summary (Tab 6 "RCA" = ticket-level detail tables, unchanged). There is no Return-request filter anywhere.

### Incremental recipes proven on 2026-11-06 (use these, do not re-derive)
- **Photo reads** (damage + RCA): a pull larger than ~100k chars is saved to a tool-results file; add `repeat('x',900) AS pad` to force that for big inline results, then copy rows with Python (never retype). Contact sheets: `damage_images.py sheets` (4 per sheet) and for RCA 4 per sheet from `rca_image_pending.json`; `merge_reads.py reads.txt order.json` needs EXACTLY 10 `|` separated fields per line (`idx|brand|strength|maker|batch|expiry|mrp|type|brand_legibility|note`, type in strip/carton/invoice/bottle/tube/other) - validate `awk -F'|' 'NF!=10'` before merging (a misaligned line silently stores the wrong type).
- **Return image URLs** for tickets whose final return reason is not a complaint (No Longer Needed ...) still count as "Photo not read yet" in the RCA export: read them too (or add an RTO-only order to `rca_rto_only_orders.json`; RTO returns are not customer complaints).
- **Wrong medicine**: new orders need `rca_order_lines.json` (order_item_batches lines + names), `rca_wrongmed_raw.jsonl` rows (ordered name/bin at the order warehouse, best verified catalog candidate per received brand) - see the 2026-11-06 commit for the query shapes.
- **Item missing tags**: complained SKUs from `rca_missing_items_raw.json` (Incomplete Order lines), pack mapping from the workbook `Pack Quantity & Base Value Changes (2).xlsx` (Sheet1, header row 7), GRN signature rows from `mdm_grn_po_deltas` (grn_qty = pack size x open_po_qty, since the last pull). Orders with no return line stay "SKU not identified" - never guessed.
- **Swap**: after `build_rca.py` (swap uses rca.json t2 cap) pull facts (`marketplace_orders` meta pincode + courier from label_url), status stages (`marketplace_order_status_log` summary regex) and `marketplace_return_request.return_status` (DTO) for NEW swap orders, then `read_swap_wh.py`, `build_swap.py`, `swap_view_spec.py`. Replace 'Backed System User' by SYS in the status file.

### 2026-11-11 - why accepted counts went to 0, and what changed (read before debugging zeros)
- **Root cause:** the unattended daily routine runs in a container WITHOUT `pipeline/.zoho.env` (see `pipeline/BLOCKED.md`), so `recheck_wh_comments.py` / `pull_complaint_tickets.py` could not run; every new ticket therefore had no cached Warehouse verdict and landed in `considered_bod` (0 accepted), and the hand-fed EOD tab froze on 2026-11-03 (0 accepted). A run with the creds (this repo's owner machine) re-read the verdicts and the numbers came back (e.g. 2026-11-09: 5 admissions).
- `refresh_all.py gates` now has three core gates (verdicts read for every ticket past T-2, provisional verdicts re-read, EOD date = T-2) so a creds-less run goes RED instead of silently shipping zeros. A run that cannot make them green must say so in the commit message.
- **EOD tab is automated:** `python3 pipeline/build_eod_auto.py` (for_date = IST today - 2; verdicts from `wh_text_check.json`; packer/manifester cached in `zoho_raw90/eod_chain.json`, the script prints orders it needs). `build_eod.py` (hand-fed) is legacy.
- `pull_complaint_tickets.py` re-pulls any day that was pulled less than 2 days after it ended (a day pulled mid-day and never revisited stayed partial, e.g. 2026-11-06 held 60 of 158 tickets).
- Core raw data: incremental re-pulls go into `ch_returns_c4.jsonl` / `ch_pickers_c4.jsonl` / `ch_qc_c4.jsonl` (rows of an order present in c4 replace its older rows in c0..c3; `build_full_dataset.py` loads every chunk). `consolidated.json` can be extended from `cmp_zoho_tickets.json` (REST) for any ticket the MCP pull missed (skip Switch Orders / MRP categories, same as before).

### 2026-11-20 - sanity check, archive, live sheet (owner: "sheet not reflecting live values - sanity check everything up to T-2; never lose old data")
**7 pm routine additions (all wired into `refresh_all.py build` / `gates`):**
1. `python3 pipeline/archive_exports.py` - append-only archive `pipeline/archive/<export>_archive.json` of every row of complaints / WFR / damage / swap-baseline / swap / RCA exports
   (upsert by key, never deletes, new columns appended). The exports show 60 days; the archive keeps everything. Gate "archive intact" fails if it shrinks or misses an export row.
   All raw inputs (`zoho_raw90/*`, `ch_*_c*.jsonl`, `cmp_returns_*`, `wh_text_check.json`, `eod_history.json`) are cumulative and committed - never overwrite, only add chunks.
2. `python3 pipeline/sanity_check.py [--soft]` - recounts every number vs T-2 and writes `sanity_report.json` (shown on the sheet's Info tab). Sections: total cases (union),
   WH accepted (verdict cache vs EOD history vs baseline vs macro table), swap attribution, damage photos tagged, freshness + archive. Gate "sanity_check.py" must be green.
3. New gates: damage photos read for the whole **60-day** window (was 30), swap cases attributed (no "Pair not identified"/"Unclassified"), archive intact, **Zoho Desk access**
   (a revoked/creds-less run goes red instead of shipping zeros), sanity check.
**Union integrity fix:** the Zoho REST search skipped tickets that the dashboard pull (data.json) holds (e.g. 268555, an admitted wrong-SKU ticket). `build_complaints.py` adds back every
dashboard ticket inside the REST window that the REST pull lacks (`supplement: True`), so the baseline never has fewer tickets than the dashboard. `test_complaints.py` mirrors this.
**Classifier / audit (accepted = subjective read of an explicit admission):** new phrases (different/deferent batch, price mismatch, without ice pack, did not remove ... ADMISSION; proper
ice pack / packing ... DENIAL; many procedural NEUTRAL phrases) with fixtures in `test_wh_comment_classifier.py` (99/99). `recheck_wh_comments.py` re-reads `denied` for 7 days (a later
admission on the same thread wins) and never downgrades `admitted`; `audit_admitted.py [--fix]` re-reads every admitted verdict of the last 60 days live (found 262892, 264893 were
mis-paired MCP batches). Always pair comments to tickets by `ticketNumber`.
**EOD:** `build_eod_auto.py` also appends each day to `eod_history.json` (kept forever, 60 days backfilled).
**Photo reading recipe (works, ~350 images in one session):** pending orders = complaint rows with `Photo bucket == "Photo not read yet"` in the window -> `zoho_raw90/damage_pending_orders.json`;
ClickHouse (return items join request; `ri.reason != 'RTO'`; add `repeat('x',3000) AS pad`) -> `python3 pipeline/save_ch_result.py <tool-results file> damage_images_raw.json`;
`python3 pipeline/damage_images.py sheets pipeline/damage_sheets` (gitignored, customer photos); read every `sNNN.jpg` and write `IDX CODE` lines to `damage_sheets/codes.txt`
(P primary pack, L leak, O outer shipper, C carton, Q quality, D label/closure/device, N none, X not relevant); `damage_images.py merge damage_sheets/codes.txt`; copy codes.txt to
`zoho_raw90/damage_read_codes_<date>.txt`. 2026-11-20: all 122 orders of the last 30 days read, no new category needed (seal-torn / cap-broken fold into D, wet-stained shipper into O/L).
**Google Sheet** (`gsheet/Code.gs`, README there): tab order Summary > WFR funnel > Order damage > Order Swap > raw tabs > Info; raw tabs are upsert-only caches (archive U export); views
show "Data through D" and turn red STALE when >2 days behind; triggers 07:00 and 21:00 IST; other tabs (e.g. "sreeniketh") are never touched. The user must re-paste Code.gs after changes.
**KNOWN BLOCKER (2026-11-20):** Zoho Desk REST and MCP both return `USER_NOT_IN_ORG` for org 60026539570 (the refresh token now only sees org 60071308330 = empty FREE org). Until the
self-client is re-authorised by an org admin, ticket pulls, WH-comment reads, `pull_dependency`, swap/RCA refresh cannot run; gates show Zoho access / swap / RCA / verdict gaps RED.

### 2026-11-22 - Zoho Desk MCP fallback while REST is revoked (connector worked again, REST still 403)
When `zoho_auth` REST fails but the Zoho Desk MCP works (check `getOrganizations`/`searchTickets` with orgId 60026539570), run the same steps by hand with these helpers:
- Tickets: `searchTickets` with `createdTimeRange`, `fields="ticketNumber,createdTime,cf_order_id,cf_sub_disposition,cf_dependency"`, `customField1="cf_dispositions:Return and Pickup"` (99% of complaint
  tickets), one UTC day per call; write `num|HH:MM:SS|order|sub-disposition` lines and run `python3 pipeline/ingest_tickets.py <YYYY-MM-DD> <file>`; then `extend_consolidated.py <since>`.
- Warehouse verdicts: `searchTickets` by `ticketNumber` list (<= 14 per call, `fields="ticketNumber"` returns the internal id) then `getTicketComments(ticketId)`; put only the Warehouse-role comment
  texts into a JSON `{ticket: [[iso, text], ...]}` (`[]` = read, none) and run `python3 pipeline/ingest_wh.py <json>` - it uses the real classifier. NEVER shortcut by Dependency: 4 of 14
  non-Warehouse-dependency tickets had Warehouse comments (270126, 270140, 270331, 270250).
- Core chunk for new dashboard tickets: 4 ClickHouse pulls -> `save_ch_result.py` -> `add_core_chunk.py <N>` (c10 on 2026-11-22), then `build_full_dataset.py`, `build_report.py`, `build_eod_auto.py`, `build_macro_trend.py`.
- Provisional re-reads: the gate window is now 7 days (14 days of re-reads cost ~100k tokens for 0 admissions found in the 2026-11-22 run).

### 2026-11-22 - REST restored, RCA / swap / damage incremental steps are now part of EVERY daily run (owner: "updated without fail")
**Zoho access:** REST works again with a new self-client. To renew: Self Client at https://api-console.zoho.in (logged in as a user inside org 60026539570) -> Generate Code (scopes
`Desk.tickets.READ,Desk.basic.READ,Desk.search.READ`) -> put `ZOHO_CLIENT_ID/SECRET` in the gitignored `pipeline/.zoho.env` -> `python3 pipeline/zoho_exchange_code.py <code>`. The MCP recipe above stays the fallback.
**Order of a daily run** (all of it, in this order; `refresh_all.py gates` must be green before the push):
1. `refresh_all.py plan` -> ClickHouse return pulls for the listed ranges (+ core c-chunk, cold flags, EOD chain as in the numbered pipeline).
2. `refresh_all.py build` -> now also runs the deterministic RCA chain (pull_dependency, recheck_wh_comments, pull_ticket_routing, build_rca_wrongmed / inputs / extra / build_rca / item-missing tags / export / trend),
   the swap chain (pull_swap_tickets - never drops old tickets, pull_swap_routing, read_swap_wh - also reads the baseline swap tickets, build_swap, swap_view_spec), complaints, views, archive, sanity, html and ALL tests.
3. `refresh_all.py pending` -> writes and prints the four session work lists (every one must reach 0 before the push):
   a. **RCA photos not read** -> `rca_images.py`, read every contact sheet, `rca_reads_add.py` (guarantees 10 fields) + `merge_reads.py`.
   b. **RCA item-missing tags pending** -> pull return lines for the listed orders (ClickHouse `marketplace_return_items`: `quantity` = claimed qty, `order_quantity`, `missing_quantity`, `final_approved_number`; reason != 'RTO'; join
      `mdm_master_drug_data` name / pack_form / pack_quantity_value_decimal), map SKUs with the pack workbook (`~/Downloads/Pack Quantity & Base Value Changes.xlsx - Sheet1.csv`, header row 7: code, name, new pack qty, base qty,
      Single/Pack; codes missing from it are legitimate "SKU missing from pack mapping"), GRN signature rows (`mdm_grn_po_deltas`: grn_qty = pack size x open_po_qty or reciprocal, since 1 Apr). UNION the new rows into
      `rca_item_missing_orders.json` / `_sku.json` / `_inward_sig.json` (keys: order+code, order+code, code+grn+po+date; never overwrite), orders with no return line = `src: 'not identified'` row. Then build_item_missing_tags -> build_rca_export -> build_rca_trend.
   c. **Damage photos not read** -> `damage_images.py sheets|merge` (codes P/L/O/C/Q/D/N/X).
   d. **Swap residual cases not image-checked** -> `damage_images.py sheets swap_sheets swap_unpaired_images_raw.json swap_unpaired_orders.json` (generalised: raw file + order list are arguments) after saving the ClickHouse return-item
      `image_urls` of the listed orders; READ every sheet, then CROP + enlarge each invoice / courier label (`rca_images/<hash>.jpeg`, header region) to read its Order ID - sheets are too small to read ids. A different id = the other order of
      the swap: add `[a, b]` to `swap_pairs_seed.json` `image_pairs.pairs`, pull `swap_orders.json` (wh/pincode/courier), `swap_status_raw.txt` (stages; 'Backed System User' -> SYS) for BOTH orders, `build_swap.py`.
      Orders with no return request: `fetch_swap_images.py <ticketNumber>` (Zoho ticket attachments). Whatever you tried goes into `image_checked.orders` of the seed (illegible digits are never guessed).
4. `refresh_all.py gates`, commit, `git fetch && git merge origin/main && git push origin main`.
**Swap definition change (2026-11-22):** the Order Swap case list is no longer only the ticket-text scan - every in-scope swap complaint of the complaint baseline (return reason "order swap" / ticket typed Order swap) without a case is added
(`build_swap.py`, "baseline swap complaints"), ticketless ones with an empty Ticket ID. Gates: "swap complaints all covered by a case" (100%) and "swap residual cases image-checked". "Pair not identified" / "Unclassified" stay visible
buckets (no readable evidence of the other order after image check) - they are reported, never forced into Warehouse or Logistics.

### 2026-11-26 - Zoho search paging bug (found while reconciling the sheet) and full 60-day re-verification
- **`/tickets/search` `from` is a 0-BASED offset** (the comments endpoint is 1-based). `from=1` silently dropped the FIRST ticket of every query: `pull_complaint_tickets.py` lost >=1 ticket per day (91 extra tickets found in 26 Aug - 21 Nov, 80 in 1 Jun - 19 Aug) and `pull_swap_tickets.py` lost the first hit of every query. Both are fixed: the ticket pull now queries hourly windows with NO `from` (a window of 100+ tickets is split in half) and unions with what is stored; an empty body means "past the last page" (a day with exactly 100/200/... tickets crashed the old pull).
- Re-verified every layer for the last 60 days: all Zoho days re-pulled and unioned, all provisional / denied / admitted Warehouse verdicts re-read live (114 admitted re-confirmed, 0 disagreements; 13 verdicts changed, 1 new admission), ClickHouse returns re-pulled 20 Sep - 25 Nov, core dataset joins (`add_core_chunk.py 14`), delivered-order counts.
- **Definitions used by the Sheet's Summary and the monthly table:** "WH accepted" = in-scope complaints only (cancelled-by-customer and QC-rejected returns excluded); the unfiltered count is 2-7 higher per 30/60 days.
- **Delivered orders** (`ch_delivered_daily.json`, `build_macro_trend.py`): status-log event 70 counted ONCE per order on its FIRST delivery day, minus orders with a later cancel / lost / fake-delivered / RTO / refund event, minus test accounts (`auth_users.is_test_user`). Old logic counted distinct orders per day (an order delivered on two days counted twice) and kept later-RTO/lost/test orders.
- `refresh_all.py build` still runs the whole chain; `pending` lists the session work; `swap_facts_missing.json` lists swap orders whose facts must be pulled (build_swap skips such cases instead of crashing).

### 2026-11-27 - WFR funnel root cause now covers EVERY in-scope complaint (owner)
The old RCA sub-trees of the WFR funnel only covered ticketed complaints. `pipeline/wfr_rca.py` (inputs + rules: `pipeline/WFR_RCA_inputs.md`) now analyses every in-scope
wrong-medicine / missing-qty / expiry complaint of the last 60 days (return requests + Zoho tickets) and `build_complaints.py::add_wfr_cuts` writes columns `WFR cut 1/2/detail/basis`.
Funnel tab: per type "Root cause (every in-scope complaint)" = cut 1 -> cut 2, each node with WH accepted / WH rejected / No WH comment / not asked-or-other (`cmp_view_spec._cut_rows`;
nodes empty over the whole window are pruned).
- Wrong medicine: intended (ordered return-item SKU) vs actual (photo read): LASA / same family (same brand or salt) / completely different (+ photo shows ordered SKU / not legible / no photo);
  cut 2 bin sharing > batch overlap > other.
- Missing qty: SKU missing vs item missing; cut 2 pack quantity confusion (GRN qty = pack x PO qty before the complaint, catalog/MDM pack conflict) > single-vs-pack (multipack SKU; ticket text via
  `scan_pack_text.py`) > counting issue. Orders with no return line = "Not determinable".
- Expiry: expired / near expiry (<= 6 months) / allocation correct, at ALLOCATION time; cut 2 = batch has multiple expiry year-months in warehouse inventory.
- Rows older than 60 days read "Older than the 60-day RCA window"; unpulled inputs read "Inputs pending" (gate `WFR root-cause inputs complete`, `refresh_all.py pending` item 5 ->
  `zoho_raw90/wfr_rca_pending.json`). After pulling, append the orders / brands to `zoho_raw90/wfr_inputs_done.json`. Test: `python3 pipeline/test_wfr_rca.py`.

### 2026-11-27 - Warehouse error log (owner: "tickets logged by the warehouse team saying they made these mistakes - tally, add missing")
Google Sheet "Pan India errors sheets" (id 1uDa_W4mPkiWnr5y8xckobhbJ3fW_pvnFDfFPzxqdhHo, live tab "October" = gid 128620232; Drive MCP `download_file_content` text/csv returns that tab; the
other monthly tabs are older than our data) = the Warehouse's own list of order-level mistakes (Short qty / Wrong sku / Switch order / Excess / Wrong MRP). It has NO ticket ids, only order ids.
`pipeline/wh_error_log.py <csv>` merges it into `zoho_raw90/wh_error_log.json` (cumulative) and writes `admitted` verdicts (source `wh_error_log`) for the order's same-type complaint tickets
(else its other WFR-type tickets; never swap / damage tickets) into `wh_text_check.json`, so Tab 1, EOD, baseline and RCA all see them. `build_complaints.py::apply_wh_error_log` also marks the order's
complaint rows WH accepted + column `WH error log` = Yes even with no complaint ticket (funnel row "WH accepted without a complaint ticket"). Orders with no return row stay `no_return_record` on
Tab 1 by design. Run the CSV download + merge each daily refresh (`refresh_all.py pending` item 0). sanity_check section 7 tallies the log against WH accepted.
Owner decision (2026-11-27): a logged order whose return was cancelled by the customer or rejected at QC is NOT counted (same in-scope rule as everywhere). `wh_error_log.json` carries `scope: out` for
those orders (derived from the complaint export; older orders from the Jun-Nov historic rebuild) and `wh_error_log.py` never writes verdicts for them. Aug check: 93 logged August orders = 69 already
accepted + 6 real misses (added) + 12 out of scope (10 QC-rejected, 2 cancelled) + 3 dated July + 3 with no WFR complaint.

### 2026-11-30 - expiry funnel rebuilt (L1 / L2 / L3..L5) and the month-on-month Summary table (owner)
**Expiry funnel** (`pipeline/wfr_expiry.py`, inputs in `pipeline/WFR_RCA_inputs.md`): L1 = what the CUSTOMER received - Expired outright | Near expiry - read from the photo the customer shared (printed
expiry vs delivery date), else the Zoho complaint text (`scan_expiry_text.py`), else the system allocation (flagged basis `system`); L2 = the standard WH split (accepted / rejected / no comment / not asked) under each L1
and each leaf; L3..L5 = columns `WFR cut 2..4`. Expired: expired at allocation (DB expiry < order date) | invoice vs CX claim mismatch -> batch matches / differs -> multiple expiries in the system | single expiry
(print differs) | older / other batch in circulation at PRX | batch not in inventory | unable to tell | claim matches allocation | unable to tell. Near expiry: claim matches allocation -> shelf life at delivery
(<3 / 3-8 / 8+ months) | claim differs -> same batch breakdown | no batch/expiry evidence. The WFR tree is now nested (`wfr_rca.TREE`, `tree_paths`, `cmp_view_spec._cut_rows` recurses; tests `test_wfr_expiry.py`,
`test_wfr_rca.py`). All 94 return-request expiry complaints of the 60-day window had their photos read (2026-11-30, ~200 images). Unpulled inputs read "Inputs pending" (gate); `refresh_all.py pending` lists them.
**Month-on-month table** (Summary tab, ABOVE the 8x3 table): `build_monthly.py` -> `cmp_monthly.json` + `delivered_daily_export.json` (Python, website + test oracle); the Sheet writes the same table as FORMULAS
(`Code.gs` `monthlySpec_` / `monthlyFormulas_`: SUM / COUNTUNIQUE(FILTER(...)) over the "WFR raw data" and new "Delivered raw" tabs), so it never goes stale and is traceable. Rows: delivered orders, WFR complaints
(unique orders), complaints / orders %, per 1,000, per day, accepted (unique orders, in scope), accepted / orders %, per day, accepted % of complaints. `test_monthly_js.js` evaluates the generated formula strings
over the raw tabs rebuilt from git and compares every cell with Python. Raw WFR tab has a new column `Live` (Yes = in the latest export | History = before the export window | Dropped = inside the window but no
longer exported, its final return reason changed): Dropped rows are ignored by the formulas and by computeView_. History Jun 1 - Aug 25 was backfilled into `archive/*` from a sandbox rebuild
(`backfill_hist_archive.py`, one-off); delivered counts Jun 1 - Jul 19 are in `zoho_raw90/ch_delivered_daily_hist.json` (pull query in the `build_monthly.py` docstring). Gate: delivered counts reach T-2.

### 2026-11-30 - one "as of" for every layer, refresh through 27 Nov, and what a full run needs (owner: "update the refresh only till 27 Nov so all data is at the same level")
- `WFR_DATA_THROUGH=YYYY-MM-DD` (`pipeline/asof.py`) makes every builder, gate and the sanity check behave as if the run happened on that day + 2 (T-2 = that day): complaints, Warehouse T-2, macro table, EOD, RCA, swap, month table. Unset = the real clock.
  Example: `WFR_DATA_THROUGH=2026-11-27 python3 pipeline/refresh_all.py build` then `... gates` (all 25 gates green on 2026-11-30 at this cap). The expiry funnel (`test_wfr_expiry.py`, gate "WFR root-cause inputs complete") is part of the build.
- Session work that a full run needed (all listed by `refresh_all.py pending`, every list must be 0): damage photos (`damage_images.py sheets|merge`), RCA / wrong-medicine photos + inputs (`wfr_wm_*`, `rca_order_lines.json`, brands in
  `wfr_inputs_done.json`) AND the legacy RCA tab inputs for the same tickets (`rca_wrongmed_raw.jsonl` rows, `rca_expiry_raw.jsonl`, `rca_damaged_noncold.json` lines - Tab 6 still reads them), item-missing tags
  (`python3 pipeline/item_tag_inputs.py` unions return lines + pack workbook + GRN rows into `rca_item_missing_*.json`; pull any order missing from `wfr_mq_lines.json` first), the swap residual (read the invoice order id, add the pair to
  `swap_pairs_seed.json`, pull `swap_orders` / `swap_status_raw` / `swap_return_status`), expiry photos + batch lookups (WFR_RCA_inputs.md), delivered-order counts (build_monthly.py docstring), Warehouse error log CSV, EOD packer/manifester for admitted orders.
- Made incremental so a run is not 90 min: `pull_swap_tickets.py 14` (last 14 days merged into the stored file) and `pull_swap_routing.py` (stored tickets are re-fetched only if among the newest ~400 numbers, checkpoints every 50).
  Still slow (live Zoho API, ~1 ticket/s): `recheck_wh_comments.py --extra` (~1,200 provisional tickets, 20-45 min) - run it once per session, not twice.

### 2026-12-01 - wrong-medicine funnel rebuilt like the expiry one (owner)
L1 image read (ordered exactly | same family / LASA | completely different | not clear) -> L2 Warehouse split incl. "batch not related" / "footage not available" (new export column
`WH reason`, appended last in `build_complaints.COLUMNS`; `cmp_view_spec._wh_split(extended=True)` for wrong medicine only) -> L3 bin sharing > batch sharing > variant mix-up > repeat pair > no
correlation | not checkable. Details in `pipeline/WFR_RCA_inputs.md`. Tests: `test_wfr_rca.py` (tree paths + L2 split adds up), `node pipeline/test_view_js.js wfr`.
