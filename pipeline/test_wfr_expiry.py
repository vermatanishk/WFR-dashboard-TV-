"""Rule tests for the expiry funnel (wfr_expiry.py): synthetic complaints for every branch of the tree."""
import sys

import wfr_expiry as X

bad = 0


def check(name, ok, extra=""):
    global bad
    print(("PASS " if ok else "FAIL ") + name + (" " + str(extra) if extra and not ok else ""))
    bad += 0 if ok else 1


def data(alloc, reads=None, text=None, lookup=None):
    d = X.Data.__new__(X.Data)
    d.reads = {1: reads or []}
    d.names = {10: "Testomax 10mg Tablet"}
    d.alloc = {(1, 10): alloc}
    d.text = text or {}
    d.lookup = lookup or {}
    d.done = {1}
    d.img_done = {1}
    return d


def A(batch="BATCH1", expiry="2027-03-01", alloc_at="2026-10-01 10:00:00", delivered="2026-10-04 10:00:00", inv=None):
    return {"order_id": 1, "drug_code": 10, "batch": batch, "expiry": expiry, "alloc_at": alloc_at, "delivered_at": delivered, "inv_expiries": inv or [expiry]}


def R(batch=None, expiry=None, brand="Testomax 10mg"):
    return {"brand": brand, "batch": batch, "expiry": expiry, "image_type": "carton"}


def run(d, ticket=None):
    return X.classify(d, 1, [10], ticket, True)


# helpers
check("month end", X.month_end("2027-01") .isoformat() == "2027-01-31" and X.month_end("02/2028").isoformat() == "2028-02-29" and X.month_end("2027-03-01").isoformat() == "2027-03-31")
check("OCR batch: one edit", X.same_batch("TAC5004A", "TAAC5004A") and X.same_batch("CT-023", "CT-823"))
check("short / empty batch never matches", not X.same_batch("AT-2", "AT-2502") and not X.same_batch("", "B1234"))
check("year-digit batches are two batches when the expiry differs", X.alloc_match("AVLH24003", X.month_end("2026-01"), [A("AVLH26003", "2027-01-01")]) is None)
check("one-edit batch with the same expiry month is the same batch", X.alloc_match("TAC5004A", X.month_end("2027-01"), [A("TAAC5004A", "2027-01-01")]) is not None)

# Expired outright
r = run(data([A(expiry="2026-09-01", delivered="2026-10-04 10:00:00")], [R("BATCH1", "09/2026")]))
check("expired at allocation: DB expiry before the order date", r[:2] == [X.E_OUT, X.X_ALLOC], r)
r = run(data([A("BATCH1", "2027-03-01")], [R("BATCH1", "03/2026")]))
check("expired, same batch, different print, single expiry in system", r[:4] == [X.E_OUT, X.X_MISM, X.B_SAME, X.R_SINGLE], r)
r = run(data([A("BATCH1", "2027-03-01", inv=["2027-03-01", "2026-03-01"])], [R("BATCH1", "03/2026")]))
check("expired, same batch, multiple expiries in the system", r[:4] == [X.E_OUT, X.X_MISM, X.B_SAME, X.R_MULTI], r)
r = run(data([A("BATCH1", "2027-03-01")], [R("OLD9", "03/2026")], lookup={"10|OLD9": {"exists": True, "expiries": ["2026-03-01"], "orders": 5}}))
check("expired, other batch that existed at PRX", r[:4] == [X.E_OUT, X.X_MISM, X.B_DIFF, X.R_OLDER], r)
r = run(data([A("BATCH1", "2027-03-01")], [R("GHOST1", "03/2026")], lookup={"10|GHOST1": {"exists": False, "expiries": [], "orders": 0}}))
check("expired, batch not in inventory", r[:4] == [X.E_OUT, X.X_MISM, X.B_DIFF, X.R_NONE], r)
r = run(data([A("BATCH1", "2027-03-01")], [R("GHOST1", "03/2026")], lookup={"10|GHOST1": {"exists": True, "expiries": ["2026-03-01", "2026-06-30"], "orders": 5}}))
check("expired, other batch with several expiries", r[:4] == [X.E_OUT, X.X_MISM, X.B_DIFF, X.R_MULTI], r)
r = run(data([A("BATCH1", "2027-03-01")], [R(None, "03/2026")]))
check("expired, expiry shown but no legible batch", r[:4] == [X.E_OUT, X.X_MISM, X.B_DIFF, X.R_UNABLE], r)
r = run(data([A("BATCH1", "2027-03-01")], []), ticket="T1") if False else run(data([A("BATCH1", "2027-03-01")], [], text={"T1": {"expired": True, "near": False, "claimed_expiry": None, "claimed_batch": None}}), "T1")
check("expired by ticket text only -> unable to tell", r[:2] == [X.E_OUT, X.X_TELL], r)
r = run(data([A("BATCH1", "2026-09-30", delivered="2026-10-04 10:00:00", alloc_at="2026-09-28 10:00:00")], [R("BATCH1", "09/2026")]))
check("claim = allocation, valid at order date, expired by delivery", r[:2] == [X.E_OUT, X.X_MATCH], r)

# Near expiry
for exp, bucket in (("2026-12-01", X.S_LT3), ("2027-03-01", X.S_3_8), ("2027-09-01", X.S_8P)):
    ym_ = exp[5:7] + "/" + exp[:4]
    r = run(data([A("BATCH1", exp)], [R("BATCH1", ym_)]))
    check(f"near expiry matching the allocation, {bucket}", r[:3] == [X.E_NEAR, X.N_MATCH, bucket], r)
r = run(data([A("BATCH1", "2027-03-01")], [R("OLD9", "11/2026")], lookup={"10|OLD9": {"exists": True, "expiries": ["2026-11-01"], "orders": 5}}))
check("near expiry, claim differs -> batch breakdown", r[:4] == [X.E_NEAR, X.N_MISM, X.B_DIFF, X.R_OLDER], r)
r = run(data([A("BATCH1", "2027-03-01")], [], text={"T1": {"expired": False, "near": True, "claimed_expiry": None, "claimed_batch": None}}), "T1")
check("near expiry by text only -> shelf life of the allocation", r[:3] == [X.E_NEAR, X.N_NOEV, X.S_3_8], r)
r = run(data([A("BATCH1", "2029-03-01")], []))
check("no customer evidence and a long shelf life -> not determinable", r[0] == X.E_ND, r)
r = run(data([A("BATCH1", "2027-01-01")], []))
check("no customer evidence, allocation <= 6 months -> near expiry on the system view", r[:2] == [X.E_NEAR, X.N_NOEV] and r[5].startswith("system"), r)

# plumbing
d = data([A()]); d.done = set()
check("inputs not pulled -> pending", run(d)[0] == X.PENDING)
d = data([A()]); d.img_done = set()
check("photos not read -> pending", run(d)[0] == X.PENDING)
d = data([A()], text={})
check("ticket text not scanned -> pending", X.classify(d, 1, [10], "T9", True)[0] == X.PENDING)
d = data([A("BATCH1", "2027-03-01")], [R("GHOST1", "03/2026")])
check("unknown claimed batch -> pending lookup", run(d)[:4] == [X.E_OUT, X.X_MISM, X.B_DIFF, X.PENDING], run(d))
paths = list(__import__("wfr_rca").tree_paths(X.TREE))
check("tree labels are unique within a parent", all(len({l for l, _ in kids}) == len(kids) for _, kids in X.TREE))
print(f"\n{bad} failure(s)")
sys.exit(1 if bad else 0)
