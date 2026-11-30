"""
Builds pipeline/macro_trend.json for Tab 1's "Everything" macro trend table -
a filter-free, whole-network view: Delivered Orders, Return Requested (%% of
delivered), WH Accepted, Total WFR (WH-accepted errors per 1,000 delivered
orders - highlighted yellow on the dashboard), and WH Accepted broken down
into the 5 categories that sum to it. No date range / category / location
filters apply to this table on purpose - it's the one place on the
dashboard meant to show the unfiltered whole picture.

Columns: 3-month total | last-month total | last-2-weeks total | then one
column per day, most recent complete day first, going backwards.

T-2 CAP (added 2026-10-09): the table stops at T-2, i.e. the IST calendar
date of the data pull (data.json `generated_at`) minus 2 days - the same
convention as the Zoho EOD tab (a run on the 22nd shows the 20th). The
Warehouse team needs time to investigate and comment on a ticket before it
can be called accepted or denied; in the last 2 days WH Accepted is
structurally understated (and worse, a ticket read before WH has commented
gets cached as `no_wh_comment` - see CLAUDE.md), so those days are held back
rather than shown as a misleadingly low number. The anchor is the pull time,
not the wall clock, so re-building from an old pull doesn't silently pull
the cut-off forward. The tiles/charts/ticket list elsewhere on Tab 1 are NOT
capped, so their totals can exceed this table's by the last-2-days tickets;
`excluded_tickets` below records exactly how many.

Apart from that cap, every ticket in data.json is counted here - the day
list is the union of every day that has a ticket AND every day that has a
delivered-orders count, never a "drop the last day as partial" window. An
earlier version dropped the most recent day on the theory that it's always a
partial refresh-day artifact; in practice the daily refresh runs in the
evening (see CLAUDE.md), so that day is essentially complete, and dropping it
silently undercounted this table's totals against the rest of the dashboard.
Without the T-2 cap, the "Total issues raised" tile and this table's "Return
Requested" 3-month total must be equal; with it they differ by exactly
`excluded_tickets` - if they differ by more, something in this reconciliation
broke. A day with tickets but no matching delivered-orders entry yet
(ch_delivered_daily.json not refreshed as far forward) shows "–" for that
day's rate cells rather than dropping the tickets themselves.

Delivered-orders counts come from ClickHouse `marketplace_order_status_log`
(current_status_id = 70, i.e. the order actually reached "delivered" - NOT
`created_at` on marketplace_orders, which is order *creation*, not delivery -
saved to zoho_raw90/ch_delivered_daily.json:
    SELECT toDate(created_at) AS day, count(DISTINCT order_id) AS delivered_orders
    FROM prx_prod_db.marketplace_order_status_log
    WHERE current_status_id = 70 AND created_at >= toDateTime('<start>')
      AND created_at < toDateTime('<end, exclusive>')
    GROUP BY day ORDER BY day
Re-run this query and overwrite the file when refreshing past its date range.
"""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from collections import defaultdict

HERE = Path(__file__).parent

IST = timezone(timedelta(hours=5, minutes=30))
T_MINUS_DAYS = 2  # same lag as the Zoho EOD tab - see the T-2 CAP note in the docstring


def pull_date_ist(generated_at):
    """IST calendar date of the data pull ('2026-09-23T12:47:00Z' -> date(2026, 9, 23))."""
    pulled = datetime.strptime(generated_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return pulled.astimezone(IST).date()

CATEGORY_ORDER = [
    ("Missing/Wrong Qty", "Missing or Short Qty"),
    ("Wrong Medicines", "Wrong Item Received"),
    ("Expiry Issue", "Expired or near Expiry"),
    ("Damaged/Defective", "Damaged"),
    ("Switch Orders", "Order Swap"),
]

MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']


def day_label(d):
    y, m, day = d.split("-")
    return f"{int(day)} {MONTHS[int(m) - 1]}"


def accepted_cell(raised, accepted):
    pct = f"{round(100 * accepted / raised)}%" if raised else "–"
    return {"raised": raised, "accepted": accepted, "pct": pct, "text": f"{raised} | {accepted} ({pct})" if raised else "0 | 0 (–)"}


def rate_cell(raised, denom):
    pct = f"{round(100 * raised / denom, 1)}%" if denom else "–"
    return {"raised": raised, "denom": denom, "pct": pct, "text": f"{raised} | {pct}" if denom else f"{raised} | –"}


def wfr_pto_cell(accepted, delivered):
    # WFR PTO = WH-accepted errors per thousand delivered orders.
    value = round(1000 * accepted / delivered, 2) if delivered else None
    return {"accepted": accepted, "delivered": delivered, "value": value, "text": f"{value:.2f}" if value is not None else "–"}


def main():
    data = json.loads((HERE / "data.json").read_text())
    tickets = [t for t in data["tickets"] if not t.get("dup_of")]     # order level: an order counts once, on its first ticket's day

    delivered_path = HERE / "zoho_raw90/ch_delivered_daily.json"
    delivered_daily = json.loads(delivered_path.read_text()) if delivered_path.exists() else {}

    raised_by_day = defaultdict(int)
    accepted_by_day = defaultdict(int)
    raised_cat_by_day = defaultdict(lambda: defaultdict(int))
    accepted_cat_by_day = defaultdict(lambda: defaultdict(int))

    for t in tickets:
        day = t["created_time"][:10]
        cat = t["category"]
        raised_by_day[day] += 1
        raised_cat_by_day[day][cat] += 1
        if t["accepted"]:
            accepted_by_day[day] += 1
            accepted_cat_by_day[day][cat] += 1

    # Union, not intersection: a day must appear if EITHER source has it, so
    # neither tickets nor delivered-order counts are ever silently dropped.
    all_days = sorted(set(delivered_daily.keys()) | set(raised_by_day.keys()))

    # T-2 cap: hold back the last 2 days, where WH hasn't had time to comment yet.
    import asof
    as_of = asof.today_ist() if asof.through() else pull_date_ist(data["generated_at"])
    cutoff = (as_of - timedelta(days=T_MINUS_DAYS)).isoformat()
    days = [d for d in all_days if d <= cutoff]
    excluded_days = [d for d in all_days if d > cutoff]
    excluded_tickets = sum(raised_by_day[d] for d in excluded_days)

    def window(n):
        return days[-n:] if n else days

    def delivered_sum(day_list):
        return sum(delivered_daily.get(d, 0) for d in day_list)

    def build_row(label, sub, is_rate_row, cat_key=None):
        def cell_for(day_list):
            raised = sum(raised_cat_by_day[d].get(cat_key, 0) if cat_key else raised_by_day[d] for d in day_list)
            if is_rate_row:
                return rate_cell(raised, delivered_sum(day_list))
            accepted = sum(accepted_cat_by_day[d].get(cat_key, 0) if cat_key else accepted_by_day[d] for d in day_list)
            return accepted_cell(raised, accepted)

        row = {
            "label": label, "sub": sub,
            "3mo": cell_for(days),
            "1mo": cell_for(window(30)),
            "2wk": cell_for(window(14)),
            "daily": {d: cell_for([d]) for d in days},
        }
        return row

    rows = []
    rows.append({
        "label": "Delivered Orders", "sub": None, "kind": "plain",
        "3mo": delivered_sum(days), "1mo": delivered_sum(window(30)), "2wk": delivered_sum(window(14)),
        "daily": {d: delivered_daily.get(d, 0) for d in days},
    })
    rows.append({**build_row("Return Requested", "(Total Raised | % of delivered orders)", is_rate_row=True), "kind": "rate"})
    rows.append({**build_row("WH Accepted", "(Total raised | WH accepted (% of raised))", is_rate_row=False), "kind": "accept"})

    def wfr_pto_for(day_list):
        accepted = sum(accepted_by_day[d] for d in day_list)
        return wfr_pto_cell(accepted, delivered_sum(day_list))

    rows.append({
        "label": "Total WFR", "sub": "(WH-accepted errors per 1,000 delivered orders)", "kind": "wfr_pto",
        "3mo": wfr_pto_for(days), "1mo": wfr_pto_for(window(30)), "2wk": wfr_pto_for(window(14)),
        "daily": {d: wfr_pto_for([d]) for d in days},
    })

    for cat_key, cat_label in CATEGORY_ORDER:
        rows.append({**build_row(cat_label, "(Raised | Accepted count (Accept %))", is_rate_row=False, cat_key=cat_key), "kind": "accept"})

    out = {
        "days": days,  # ascending; oldest first
        "day_labels": {d: day_label(d) for d in days},
        "rows": rows,
        "as_of": as_of.isoformat(),
        "t2_cutoff": cutoff,
        "excluded_days": excluded_days,
        "excluded_tickets": excluded_tickets,
    }
    (HERE / "macro_trend.json").write_text(json.dumps(out))
    print(f"Wrote macro_trend.json: {len(days)} days (through {cutoff} = T-{T_MINUS_DAYS} as of pull {as_of}), "
          f"{len(rows)} rows; held back {excluded_tickets} tickets from {excluded_days}")


if __name__ == "__main__":
    main()
