"""Tests for the all-complaint WFR root-cause cuts (wfr_rca.py) against complaints_export.json."""
import json
import sys
from collections import Counter
from pathlib import Path

import wfr_rca as W

HERE = Path(__file__).parent
bad = 0


def check(name, ok, extra=""):
    global bad
    print(("PASS " if ok else "FAIL ") + name + (" " + extra if extra and not ok else ""))
    bad += 0 if ok else 1


# unit rules
check("LASA: truzadon / trusadon", W.lasa_like("Truzadon 35mg", "Trusadon-35 MR"))
check("not LASA: unrelated names", not W.lasa_like("Olaptanol", "Flurisone"))
check("squash: Flexipep G == Flexi Pep-G", W.squash("Flexipep G Sachet 10.7gm") == W.squash("Flexi Pep-G"))
check("day-1 expiry = end of month", W._exp_date("2027-03-01").day == 31)
check("explicit expiry date kept", W._exp_date("2027-03-15").day == 15)

e = json.loads((HERE / "complaints_export.json").read_text())
C = {c: i for i, c in enumerate(e["columns"])}
last = max(r[1] for r in e["rows"])
from datetime import datetime, timedelta
first = (datetime.strptime(last, "%Y-%m-%d") - timedelta(days=W.WINDOW_DAYS - 1)).strftime("%Y-%m-%d")
LV = W.LEVEL_COLS
for typ, tree in W.TREE.items():
    rows = [r for r in e["rows"] if r[C["Complaint type"]] == typ and r[C["In scope"]] == "Yes"]
    paths = set(W.tree_paths(tree))
    def path(r):
        p = tuple(r[C[c]] for c in LV)
        while p and p[-1] == "":
            p = p[:-1]
        return p
    wrong = [r[0] for r in rows if path(r) not in paths]
    check(f"{typ}: every in-scope complaint sits on a node of the tree", not wrong, str(wrong[:5]))
    win = [r for r in rows if r[1] >= first]
    pend = [r[0] for r in win if W.PENDING in path(r)]
    check(f"{typ}: no 'Inputs pending' inside the 60-day window", not pend, f"{len(pend)} orders {pend[:6]}")
    old = [r for r in win if r[C["WFR cut 1"]] == W.OLD]
    check(f"{typ}: nothing in the window is marked 'older than window'", not old)
    out = [r for r in rows if r[1] < first and r[C["WFR cut 1"]] != W.OLD]
    check(f"{typ}: rows older than the window are marked as such", not out)
    # a node that has children must be fully split by them (no row stops half-way down the tree)
    def kids_of(prefix):
        node = tree
        for lab in prefix:
            node = next(k for l, k in node if l == lab)
        return node
    for pth in paths:
        kids = kids_of(pth)
        if kids:
            sub = [r for r in rows if path(r)[:len(pth)] == pth]
            check(f"{typ}/{' > '.join(x[:18] for x in pth)}: split completely", all(len(path(r)) > len(pth) and path(r)[len(pth)] in {l for l, _ in kids} for r in sub))
# wrong medicine: the extended Warehouse split (accepted / rejected / batch not related / footage not available / no comment / not asked) is MECE
import re as _re
tr = {r["key"]: r for r in json.loads((HERE / "cmp_wfr_trend.json").read_text())["rows"]}
split = 0
for k, r in tr.items():
    kids = [x for x in tr if _re.fullmatch(_re.escape(k) + r"_w[abdfno]", x)]
    if kids and k.startswith("ty_Wrong medicine_rc"):
        split += 1
        check(f"WM WH split adds up: {r['label'][:50]}", sum(tr[x]["3mo"]["n"] for x in kids) == r["3mo"]["n"])
check("WM WH split rows exist (batch / footage rows present)", split > 0 and any(x.endswith("_wb") for x in tr) and any(x.endswith("_wf") for x in tr))
wr = [r for r in e["rows"] if r[C["Complaint type"]] == "Wrong medicine" and r[C["WFR cut 2"]] == W.WM_PAIR]
check("repeat-pair rows really share a pair with another order", all("orders" in r[C["WFR cut detail"]] for r in wr))
oos = [r for r in e["rows"] if r[C["In scope"]] == "No" and r[C["WFR cut 1"]]]
check("excluded (cancelled / rejected) complaints carry no cut", not oos)
print(f"\n{bad} failure(s)")
sys.exit(1 if bad else 0)
