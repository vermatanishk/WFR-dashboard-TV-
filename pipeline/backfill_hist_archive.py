"""
One-off (owner, 2026-11-30): the monthly table on the Summary tab starts in June, but the live exports only carry the last 60-92 days. The Jun 1 - Aug 25 complaint rows
were rebuilt with the same pipeline in a history sandbox (complaints_export.json from a Jun 1 pull); this adds them to the append-only archives
(archive/complaints_export_archive.json and archive/cmp_wfr_export_archive.json) so the sheet's raw tabs (archive U export) hold every month.

  python3 pipeline/backfill_hist_archive.py <hist complaints_export.json>

Only rows whose (Order ID, Complaint type) key is NOT already in the archive are added (nothing is ever overwritten or removed); the Warehouse error log is applied the
same way as build_complaints.apply_wh_error_log (in-scope rows of logged orders -> WH accepted, column "WH error log" = Yes). Columns the history export did not have stay blank.
"""
import json
import sys
from pathlib import Path

import archive_exports as A

HERE = Path(__file__).parent
WFR = ("Wrong medicine", "Missing / short qty", "Expiry", "MRP / batch mismatch")


def main(path):
    hist = json.loads(Path(path).read_text())
    hc = hist["columns"]
    log = json.loads((HERE / "zoho_raw90/wh_error_log.json").read_text())
    byo = {}
    for r in hist["rows"]:
        byo.setdefault(r[0], []).append(r)
    ci = {c: i for i, c in enumerate(hc)}
    for o, rec in log.items():
        if rec.get("scope") == "out":
            continue
        lt = rec["entries"][0]["type"]
        rs = byo.get(int(o), [])
        tgt = [r for r in rs if r[ci["Complaint type"]] == lt] or ([r for r in rs if r[ci["Complaint type"]] in WFR] if lt not in ("Order swap", "Damage") else [])
        for r in tgt:
            if r[ci["In scope"]] == "Yes":
                r[ci["WH input"]] = "WH accepted"
                if "WH error log" in ci:
                    r[ci["WH error log"]] = "Yes"
    for name, types in (("complaints_export", None), ("cmp_wfr_export", WFR)):
        arch = A.load_archive(name)
        cols = list(arch["columns"])
        for c in hc:
            if c not in cols:
                cols.append(c)
        widen = len(cols) - len(arch["columns"])
        rows = [r + [""] * widen for r in arch["rows"]]
        keys = A.EXPORTS[name]
        have = {A._key(cols, r, keys) for r in rows}
        added = 0
        for r in hist["rows"]:
            if types and r[ci["Complaint type"]] not in types:
                continue
            rec = dict(zip(hc, r))
            new = [rec.get(c, "") for c in cols]
            if "WH error log" in cols and new[cols.index("WH error log")] == "":
                new[cols.index("WH error log")] = "No"
            k = A._key(cols, new, keys)
            if k not in have:
                have.add(k)
                rows.append(new)
                added += 1
        out = {**arch, "columns": cols, "key_cols": list(keys), "rows": rows, "max_rows_seen": max(arch.get("max_rows_seen", 0), len(rows))}
        (A.ARCH / f"{name}_archive.json").write_text(json.dumps(out, separators=(",", ":")))
        print(f"{name}: +{added} historic rows -> {len(rows)}")


if __name__ == "__main__":
    main(sys.argv[1])
