"""
Expiry funnel of the WFR view (owner, 2026-11-30) - what did the CUSTOMER receive, then why did the system let it happen.

  L1  what the customer received: "Expired outright" | "Near expiry" | not determinable
      Source of truth = the customer's own evidence: the printed expiry on the photo the customer shared (rca_image_check reads), else the words of the
      Zoho complaint (scan_expiry_text.py -> exp_text_claims.json), else - only when both are missing - the system's allocation (flagged basis 'system').
      Expired = the printed expiry (end of that month; day-1 expiry = end of month) is before the delivery date.
  L2  (view) the standard Warehouse split: accepted / rejected / no comment / not asked
  L3 / L4 / L5  (columns WFR cut 2 / 3 / 4)
    Expired outright ->
      Expired at allocation          the allocated batch expiry (invoice = DB) is before the allocation / order date
      Invoice vs CX claim mismatch   the batch / expiry the customer shows differs from the allocation
          -> batch matches allocation   -> batch has multiple expiries in the system | single expiry on record (print differs from record)
          -> batch differs              -> CX batch has multiple expiries in the system | older / other batch in circulation at PRX | batch does not exist in inventory | unable to tell
      CX claim matches allocation    allocation valid at order date (expired between allocation and delivery, or the claim cannot be confirmed)
      Unable to tell                 no batch / expiry on the photo or in the text
    Near expiry ->
      CX claim matches allocation    -> remaining shelf life at delivery: < 3 months | 3-8 months | 8+ months
      CX claim does not match        -> same batch / multiple-expiry breakdown as above
      No batch / expiry evidence     (text claim or system view only) -> shelf life of the allocation at delivery
Matching is OCR tolerant (batch strings that differ by one character, e.g. TAC5004A / TAAC5004A, count as the same batch).
Lookups for batches the customer shows that were NOT allocated: zoho_raw90/exp_batch_lookup.json  {"<drug>|<NORMBATCH>": {"exists", "expiries", "orders"}}
(ClickHouse: mdm_warehouse_batch_inventory + marketplace_order_item_batches for that drug code and batch); a missing lookup -> 'Inputs pending'.
"""
import difflib
import json
import re
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).parent
RAW = HERE / "zoho_raw90"

E_OUT, E_NEAR, E_ND = "Expired outright", "Near expiry", "Not determinable (no customer evidence, system shows no expiry issue)"
X_ALLOC = "Expired at allocation (invoice and DB expiry older than the order date)"
X_MISM = "Invoice vs CX claim mismatch"
X_MATCH = "CX claim matches allocation (allocation valid at order date)"
X_TELL = "Unable to tell (no batch / expiry evidence)"
N_MATCH = "CX claim matches allocation"
N_MISM = "CX claim does not match allocation"
N_NOEV = "No batch / expiry evidence from the customer (text claim or system view)"
B_SAME, B_DIFF = "Batch matches allocation", "Batch differs from allocation"
S_LT3, S_3_8, S_8P, S_UNK = "< 3 months left", "3-8 months left", "8+ months left", "Shelf life unknown (SKU not identified)"
R_MULTI = "Batch has multiple expiries in the system"
R_SINGLE = "Single expiry on record (print differs from record)"
R_OLDER = "Older / other batch in circulation at PRX"
R_NONE = "Batch does not exist in inventory"
R_UNABLE = "Unable to tell (batch not legible)"
PENDING = "Inputs pending"
OLD = "Older than the 60-day RCA window (not analysed)"

def _leaves(*labels):
    return [(x, []) for x in labels]


_BATCH_SAME = [(B_SAME, _leaves(R_MULTI, R_SINGLE)), (B_DIFF, _leaves(R_MULTI, R_OLDER, R_NONE, R_UNABLE))]
_SHELF = [(S_LT3, []), (S_3_8, []), (S_8P, []), (S_UNK, [])]
TREE = [
    (E_OUT, [(X_ALLOC, []), (X_MISM, _BATCH_SAME), (X_MATCH, []), (X_TELL, [])]),
    (E_NEAR, [(N_MATCH, _SHELF), (N_MISM, _BATCH_SAME), (N_NOEV, _SHELF)]),
    (E_ND, []),
    (PENDING, []),
    (OLD, []),
]


def norm(s):
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper())


def _lev(a, b):
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def same_batch(a, b):
    """OCR tolerant: equal after normalisation, or one edit apart (two for strings of 9+ characters)."""
    a, b = norm(a), norm(b)
    if len(a) < 4 or len(b) < 4:
        return False
    if a == b:
        return True
    return _lev(a, b) <= (2 if min(len(a), len(b)) >= 9 else 1)


def alloc_match(cb, ce, alloc):
    """The allocated row the customer's (batch, expiry) belongs to. A batch match is EXACT after normalisation; a one-character OCR difference is
    accepted only when the printed expiry month also equals the allocated one (batch codes carry year digits: AVLH24003 vs AVLH26003 are two batches)."""
    for a in alloc:
        if cb and norm(cb) == norm(a["batch"]):
            return a
    for a in alloc:
        if cb and same_batch(cb, a["batch"]) and ce and ym(ce) == ym(month_end(a["expiry"])):
            return a
    return None


def clean_batch(b):
    """A claimed batch is only usable when it has >= 4 characters and is not a date."""
    n = norm(b)
    return b if len(n) >= 4 and not re.fullmatch(r"\d{6,8}", n) else None


def month_end(ym):
    """'2027-01' or '01/2027' or '2027-01-30' -> last day of that month (a day-1 expiry also means the end of its month)."""
    s = str(ym).strip()
    m = re.fullmatch(r"(\d{4})-(\d{2})(?:-\d{2})?", s) or None
    if m:
        y, mo = int(m.group(1)), int(m.group(2))
    else:
        m = re.fullmatch(r"(\d{1,2})/(\d{2,4})", s)
        if not m:
            return None
        mo, y = int(m.group(1)), int(m.group(2))
        y = y + 2000 if y < 100 else y
    if not 1 <= mo <= 12:
        return None
    nxt = datetime(y + (mo == 12), (mo % 12) + 1, 1)
    return (nxt - timedelta(days=1)).date()


def ym(d):
    return d.strftime("%Y-%m") if d else None


def _d(s):
    return datetime.strptime(str(s)[:10], "%Y-%m-%d").date() if s else None


class Data:
    def __init__(self):
        from image_reads import reads_by_order
        self.reads = reads_by_order()
        self.names = {r["code"]: r["name"] for r in json.loads((RAW / "exp_drug_names.json").read_text())["result"]["data"]} if (RAW / "exp_drug_names.json").exists() else {}
        self.alloc = {}
        for r in json.loads((RAW / "wfr_exp_batches.json").read_text()):
            self.alloc.setdefault((r["order_id"], r["drug_code"]), []).append(r)
        self.text = json.loads((RAW / "exp_text_claims.json").read_text()) if (RAW / "exp_text_claims.json").exists() else {}
        self.lookup = json.loads((RAW / "exp_batch_lookup.json").read_text()) if (RAW / "exp_batch_lookup.json").exists() else {}
        done = json.loads((RAW / "wfr_inputs_done.json").read_text())
        self.done = set(done.get("exp", []))
        self.img_done = set(done.get("exp_img", []))      # orders whose complaint photos were pulled AND read


def _reads_for(data, order, drug, alloc, single_drug):
    """Photo reads of the order that belong to the complained SKU: same brand, or the printed batch is one of its allocated batches,
    or (one complained SKU on the order) a read without a brand name. Invoices are ignored (they only repeat the DB)."""
    from build_rca_wrongmed import same_brand
    from wfr_rca import squash
    name = data.names.get(drug) or ""
    out = []
    for r in data.reads.get(order, []):
        if r.get("image_type") == "invoice" or not (r.get("batch") or r.get("expiry")):
            continue
        b = r.get("brand") or ""
        ok = (b and name and (same_brand(name, b) or squash(name) == squash(b))) or any(same_batch(r.get("batch"), a["batch"]) for a in alloc) \
            or (not b and single_drug)
        if ok:
            out.append(r)
    return out


def _claim_from_reads(rs, alloc):
    """The customer's printed (batch, expiry month): prefer a read that does NOT match the allocation (that is what the complaint is about), else the earliest expiry."""
    cands = []
    for r in rs:
        ex = month_end(r["expiry"]) if r.get("expiry") else None
        cands.append((clean_batch(r.get("batch")), ex))
    if not cands:
        return None
    def mism(c):
        b, ex = c
        a = alloc_match(b, ex, alloc)
        return a is None or (ex is not None and ym(ex) != ym(month_end(a["expiry"])))
    cands.sort(key=lambda c: (not mism(c), c[1] or datetime(2100, 1, 1).date()))
    return cands[0]


def _shelf_bucket(exp_end, delivered):
    if not exp_end or not delivered:
        return S_UNK
    m = (exp_end - delivered).days / 30.44
    return S_LT3 if m < 3 else S_3_8 if m < 8 else S_8P


def _breakdown(data, drug, alloc, claim_batch, claim_exp):
    """-> (L4 label, L5 label, detail) for a claim that does not match the allocation, or None-pending marker."""
    ab = [a for a in alloc]
    a = alloc_match(claim_batch, claim_exp, ab) or next((x for x in ab if claim_batch and norm(claim_batch) == norm(x["batch"])), None)
    if a is not None:
        yms = {e[:7] for e in (a.get("inv_expiries") or [])} | {a["expiry"][:7]}
        if len(yms) > 1:
            return B_SAME, R_MULTI, f"batch {a['batch']}: expiries in the system {', '.join(sorted(yms))}; print shows {ym(claim_exp) or 'n/a'}"
        return B_SAME, R_SINGLE, f"batch {a['batch']}: system expiry {a['expiry'][:7]}, print shows {ym(claim_exp) or 'n/a'}"
    if not claim_batch:
        return B_DIFF, R_UNABLE, "the photo / text shows an expiry but no legible batch"
    key = f"{drug}|{norm(claim_batch)}"
    lk = data.lookup.get(key)
    if lk is None:
        return B_DIFF, PENDING, f"lookup of batch {claim_batch} pending"
    yms = {e[:7] for e in (lk.get("expiries") or [])}
    if len(yms) > 1:
        return B_DIFF, R_MULTI, f"CX batch {claim_batch}: expiries in the system {', '.join(sorted(yms))}"
    if lk.get("exists"):
        return B_DIFF, R_OLDER, f"CX batch {claim_batch} exists in PRX inventory / allocation history (allocated here: {', '.join(sorted({a['batch'] for a in ab}))})"
    return B_DIFF, R_NONE, f"CX batch {claim_batch} is not in PRX inventory or allocation history"


def _matches(cb, ce, alloc):
    """The customer's claim equals the allocation: same batch (when shown) AND same expiry month (when shown), on one allocated row."""
    for a in alloc:
        b_ok = not cb or alloc_match(cb, ce, [a]) is not None
        e_ok = not ce or ym(ce) == ym(month_end(a["expiry"]))
        if b_ok and e_ok:
            return True
    return False


def classify(data, order, drugs, ticket, has_return=True):
    """-> [L1, L3, L4, L5, detail, basis]"""
    if order not in data.done:
        return [PENDING, "", "", "", "expiry inputs of the order not pulled yet", "none"]
    if has_return and order not in data.img_done:
        return [PENDING, "", "", "", "complaint photos not pulled / read yet", "none"]
    if ticket and str(ticket) not in data.text:
        return [PENDING, "", "", "", "ticket text not scanned yet (scan_expiry_text.py)", "none"]
    txt = data.text.get(str(ticket)) if ticket else None
    best = None
    drugs = sorted(drugs)
    for d in drugs or [None]:
        alloc = data.alloc.get((order, d), []) if d else []
        rs = _reads_for(data, order, d, alloc, len(drugs) <= 1) if d else [r for r in data.reads.get(order, []) if r.get("image_type") != "invoice" and (r.get("batch") or r.get("expiry"))]
        claim = _claim_from_reads(rs, alloc) if rs else None
        basis = "photo" if claim else None
        if not claim and txt and (txt.get("claimed_expiry") or txt.get("claimed_batch")):
            claim = (clean_batch(txt.get("claimed_batch")), month_end(txt["claimed_expiry"]) if txt.get("claimed_expiry") else None)
            basis = "ticket text"
        delivered = next((_d(a.get("delivered_at")) for a in alloc if a.get("delivered_at")), None)
        alloc_at = min((_d(a["alloc_at"]) for a in alloc), default=None)
        db_exp = min((month_end(a["expiry"]) for a in alloc), default=None)
        # ---- L1
        cb, ce = claim if claim else (None, None)
        if ce and delivered:
            l1, b1 = (E_OUT if ce < delivered else E_NEAR), basis
        elif txt and (txt["expired"] or txt["near"]) and not ce:
            l1, b1 = (E_OUT if txt["expired"] and not txt["near"] else E_NEAR if txt["near"] and not txt["expired"] else (E_OUT if txt["expired"] else E_NEAR)), "ticket text"
        elif ce and not delivered:
            l1, b1 = (E_NEAR, basis)
        elif db_exp and delivered:
            sh = (db_exp - delivered).days / 30.44
            l1, b1 = (E_OUT if db_exp < delivered else E_NEAR if sh <= 6 else E_ND), "system (no customer evidence)"
        else:
            l1, b1 = E_ND, "none"
        if l1 == E_ND:
            res = [E_ND, "", "", "", "no photo / text claim and the allocation shows no expiry issue" if alloc else "no photo / text claim and no allocation row", b1]
        else:
            # ---- L3 .. L5
            if l1 == E_OUT:
                if alloc and alloc_at and db_exp and db_exp < alloc_at:
                    res = [l1, X_ALLOC, "", "", f"allocated expiry {ym(db_exp)} is before the allocation date {alloc_at}", b1]
                elif claim and (cb or ce) and alloc:
                    matches = _matches(cb, ce, alloc)
                    if matches:
                        res = [l1, X_MATCH, "", "", f"claim batch {cb or 'n/a'} / expiry {ym(ce) or 'n/a'} = allocation; delivered {delivered}", b1]
                    else:
                        l4, l5, det = _breakdown(data, d, alloc, cb, ce)
                        res = [l1, X_MISM, l4, l5, det, b1]
                else:
                    res = [l1, X_TELL, "", "", "no batch / expiry evidence" if not claim else "no allocation row", b1]
            else:
                if claim and (cb or ce) and alloc:
                    matches = _matches(cb, ce, alloc)
                    if matches:
                        res = [l1, N_MATCH, _shelf_bucket(ce or db_exp, delivered), "", f"claim = allocation; expiry {ym(ce or db_exp)}, delivered {delivered}", b1]
                    else:
                        l4, l5, det = _breakdown(data, d, alloc, cb, ce)
                        res = [l1, N_MISM, l4, l5, det, b1]
                else:
                    res = [l1, N_NOEV, _shelf_bucket(db_exp, delivered), "", f"allocation expiry {ym(db_exp) or 'n/a'}, delivered {delivered or 'n/a'}", b1]
        rank = (res[0] != E_OUT, res[0] == E_ND, PENDING in res)
        if best is None or rank < best[0]:
            best = (rank, res)
    return best[1]


def needed_lookups(complaints):
    """(drug, claimed batch) pairs the classification still needs from ClickHouse."""
    data = Data()
    need = set()
    for c in complaints:
        for d in c["drugs"]:
            alloc = data.alloc.get((c["order"], d), [])
            rs = _reads_for(data, c["order"], d, alloc, len(c["drugs"]) <= 1)
            cl = _claim_from_reads(rs, alloc) if rs else None
            if cl and cl[0] and alloc and alloc_match(cl[0], cl[1], alloc) is None and f"{d}|{norm(cl[0])}" not in data.lookup:
                need.add((d, cl[0]))
    return sorted(need)
