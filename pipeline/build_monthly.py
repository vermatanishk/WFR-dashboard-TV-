"""
Month-on-month table of the Summary tab (owner, 2026-11-30) -> delivered_daily_export.json + cmp_monthly.json.

  Total orders (delivered, net)       ch_delivered_daily(_hist).json: each order once on its FIRST delivery day, minus later cancelled / lost / RTO / refunded, minus test accounts
  WFR complaints (unique orders)      distinct Order IDs with a WFR-type complaint (wrong medicine, missing qty, expiry, MRP/batch) created in the month - cancelled / rejected returns included
  WFR accepted (unique orders)        distinct Order IDs with an IN-SCOPE WFR complaint whose WH input = WH accepted (cancelled-by-customer and QC-rejected returns excluded)
  ratios                              complaints / orders (%), per 1,000 orders, per day (calendar days of the period), accepted / orders (%), accepted % of complaints

The sheet computes the same numbers with FORMULAS over its raw tabs ("WFR raw data" = archive U export, "Delivered raw"); this script is the independent Python
calculation used for the website and as the test oracle (test_monthly.py).  A raw row that is in the window but no longer in the latest export (its final return
reason changed after it was first seen) is DROPPED, exactly like the sheet's "Live" column does: rows before the export window are kept (history).
DELIVERED DAILY PULL (ClickHouse, run daily for the days not yet in zoho_raw90/ch_delivered_daily.json, which holds Jul 20 onwards; ch_delivered_daily_hist.json holds Jun 1 - Jul 19):
    WITH sl AS (SELECT order_id, current_status_id AS st, created_at AS ts FROM (SELECT * FROM prx_prod_db.marketplace_order_status_log WHERE created_at >= '<start - 40 days>'
           AND current_status_id IN (70,80,81,85,90,102,103,104,107,108,112,113,115,117,120,125,155,156,160,161,165,166) ORDER BY _peerdb_version DESC LIMIT 1 BY id) WHERE _peerdb_is_deleted=0),
      fd AS (SELECT order_id, minIf(ts, st=70) AS d1, countIf(st=70) AS n70, groupArrayIf(ts, st != 70) AS bad_ts FROM sl GROUP BY order_id HAVING n70 > 0),
      ord AS (SELECT order_id, any(user_id) AS uid FROM (SELECT * FROM prx_prod_db.marketplace_orders WHERE created_at >= '<start - 120 days>' ORDER BY _peerdb_version DESC LIMIT 1 BY id)
           WHERE _peerdb_is_deleted=0 GROUP BY order_id),
      usr AS (SELECT user_id, is_test_user FROM (SELECT * FROM prx_prod_db.auth_users ORDER BY _peerdb_version DESC LIMIT 1 BY user_id) WHERE _peerdb_is_deleted=0)
    SELECT toString(toDate(fd.d1)) AS day, countIf(NOT arrayExists(t -> t > fd.d1, fd.bad_ts) AND coalesce(usr.is_test_user, 0) = 0) AS delivered_orders
    FROM fd LEFT JOIN ord ON ord.order_id = fd.order_id LEFT JOIN usr ON usr.user_id = ord.uid WHERE fd.d1 >= '<start>' GROUP BY day ORDER BY day
  (status 70 = delivered; the other ids = cancelled / lost / RTO / refund events; a later such event removes the order).  Re-pull the last ~10 days each run (a late event can remove an order).

Months: June 2026 .. the month of the T-2 cap; the last month is month-to-date ("Nov (1-25)").
"""
import calendar
import json
from datetime import date, datetime, timezone
from pathlib import Path

HERE = Path(__file__).parent
RAW = HERE / "zoho_raw90"
START = "2026-06"
WFR = ("Wrong medicine", "Missing / short qty", "Expiry", "MRP / batch mismatch")
MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def months(cap):
    y, m = int(START[:4]), int(START[5:])
    cy, cm = int(cap[:4]), int(cap[5:7])
    out = []
    while (y, m) <= (cy, cm):
        last = calendar.monthrange(y, m)[1]
        frm, to = f"{y}-{m:02d}-01", f"{y}-{m:02d}-{last:02d}"
        label = MON[m - 1]
        if to > cap:
            to, label = cap, f"{MON[m - 1]} (1-{int(cap[8:])})"
        out.append({"label": label, "from": frm, "to": to, "days": (date.fromisoformat(to) - date.fromisoformat(frm)).days + 1})
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def delivered():
    d = json.loads((RAW / "ch_delivered_daily_hist.json").read_text())
    d.update(json.loads((RAW / "ch_delivered_daily.json").read_text()))      # the live file wins where both hold a day
    return dict(sorted(d.items()))


def live_wfr_rows():
    """WFR rows of the sheet's raw tab (archive U export) minus the rows dropped from the latest export inside its window."""
    arch = json.loads((HERE / "archive/cmp_wfr_export_archive.json").read_text())
    exp = json.loads((HERE / "cmp_wfr_export.json").read_text())
    ec = {c: i for i, c in enumerate(exp["columns"])}
    live = {(r[ec["Order ID"]], r[ec["Complaint type"]]) for r in exp["rows"]}
    ac = {c: i for i, c in enumerate(arch["columns"])}
    rows = []
    for r in arch["rows"]:
        k = (r[ac["Order ID"]], r[ac["Complaint type"]])
        if r[ac["Created date"]] >= exp["window_start"] and k not in live:
            continue
        rows.append({"order": r[ac["Order ID"]], "type": r[ac["Complaint type"]], "date": r[ac["Created date"]], "scope": r[ac["In scope"]], "wh": r[ac["WH input"]]})
    return rows, exp


def main():
    rows, exp = live_wfr_rows()
    dl = delivered()
    cap = exp["t2_cap_date"]
    ms = months(cap)
    cols = []
    for m in ms:
        sel = [r for r in rows if r["type"] in WFR and m["from"] <= r["date"] <= m["to"]]
        orders = sum(v for k, v in dl.items() if m["from"] <= k <= m["to"])
        comp = len({r["order"] for r in sel})
        acc = len({r["order"] for r in sel if r["scope"] == "Yes" and r["wh"] == "WH accepted"})
        cols.append({"orders": orders, "complaints": comp, "accepted": acc, "days": m["days"]})
    R = lambda f: [f(c) for c in cols]
    rows_out = [
        ("orders", "Total orders (delivered, net)", "each order once, first delivery day; excl. later cancelled / lost / RTO and test accounts", R(lambda c: c["orders"]), "int"),
        ("complaints", "WFR complaints (unique orders)", "wrong medicine, missing / short qty, expiry, MRP / batch - union of return requests and Zoho tickets", R(lambda c: c["complaints"]), "int"),
        ("complaints_ratio", "WFR complaints / orders", "complaints (unique orders) as % of delivered orders", R(lambda c: 100 * c["complaints"] / c["orders"] if c["orders"] else None), "pct2"),
        ("complaints_per_1000", "WFR complaints per 1,000 orders", "", R(lambda c: 1000 * c["complaints"] / c["orders"] if c["orders"] else None), "dec2"),
        ("complaints_per_day", "Complaints per day", "calendar days of the period", R(lambda c: c["complaints"] / c["days"]), "dec1"),
        ("accepted", "WFR accepted (unique orders, in scope)", "Warehouse admitted the mistake; cancelled / QC-rejected returns excluded", R(lambda c: c["accepted"]), "int"),
        ("accepted_ratio", "WFR accepted / orders", "accepted (unique orders) as % of delivered orders", R(lambda c: 100 * c["accepted"] / c["orders"] if c["orders"] else None), "pct2"),
        ("accepted_per_day", "Accepted per day", "calendar days of the period", R(lambda c: c["accepted"] / c["days"]), "dec1"),
        ("accepted_pct", "Accepted % of complaints", "", R(lambda c: 100 * c["accepted"] / c["complaints"] if c["complaints"] else None), "pct1"),
    ]
    fmt = {"int": lambda v: f"{v:,}", "pct2": lambda v: f"{v:.2f}%", "dec2": lambda v: f"{v:.2f}", "dec1": lambda v: f"{v:.1f}", "pct1": lambda v: f"{v:.1f}%"}
    out = {"months": ms, "t2_cap_date": cap, "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "rows": [{"key": k, "label": l, "sub": s, "values": v, "text": [fmt[f](x) if x is not None else "-" for x in v], "fmt": f} for k, l, s, v, f in rows_out]}
    (HERE / "cmp_monthly.json").write_text(json.dumps(out, separators=(",", ":")))
    dd = {"columns": ["Created date", "Delivered orders"], "rows": [[k, v] for k, v in dl.items() if k <= cap], "t2_cap_date": cap, "generated_at": out["generated_at"]}
    (HERE / "delivered_daily_export.json").write_text(json.dumps(dd, separators=(",", ":")))
    print("month".ljust(34), *[m["label"].rjust(12) for m in ms])
    for r in out["rows"]:
        print(r["label"][:34].ljust(34), *[t.rjust(12) for t in r["text"]])


if __name__ == "__main__":
    main()
