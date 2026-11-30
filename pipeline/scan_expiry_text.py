"""
Customer claim from the Zoho complaint text for expiry complaints (owner, 2026-11-30) -> zoho_raw90/exp_text_claims.json.
The Level-1 cut of the expiry funnel is "what did the customer receive: expired outright or near expiry". The customer's own evidence (a shared photo,
or the words in the ticket) is more reliable than the system, so each expiry ticket is scanned for:
  expired   the customer says it is already expired / past its date
  near      the customer says short expiry / near expiry / few months left
  claimed_expiry  'YYYY-MM' the customer states for the received pack (if any)    claimed_batch  batch the customer states (if any)
Only these signals are stored - never the text (public repo, names / phones).  Incremental: tickets already present are skipped unless --all.
Run: python3 pipeline/scan_expiry_text.py [--all]   (tickets = Ticket IDs of the in-scope expiry complaints of complaints_export.json)
"""
import json
import re
import sys
import time
from pathlib import Path

from zoho_auth import desk_get

HERE = Path(__file__).parent
RAW = HERE / "zoho_raw90"
OUT = RAW / "exp_text_claims.json"
MON = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
EXPIRED = re.compile(r"already expired|has expired|have expired|is expired|was expired|expired (?:medicine|product|item|on|in|date)|expiry (?:date )?(?:has )?(?:passed|over|crossed)|past (?:the )?expiry|beyond (?:the )?expiry|out of date|expired\b", re.I)
NEAR = re.compile(r"near(?:ing)? expiry|short expiry|short[- ]dated|about to expire|going to expire|expir(?:es|ing) (?:in|on|by|soon)|(?:\d+|one|two|three|four|five|six)\s*months?\s*(?:left|remaining|validity|only)|less than (?:\d+|one|two|three|four|five|six)\s*months?|expiry (?:in|of|is) (?:next )?(?:month|\d)", re.I)
DATE = re.compile(r"(?:exp(?:iry)?\.?\s*(?:date)?\s*[:\-]?\s*)(?:(\d{1,2})\s*[/\-]\s*(\d{2,4})|([A-Za-z]{3})[a-z]*\.?[\s,\-']*(\d{2,4}))", re.I)
BATCH = re.compile(r"batch\s*(?:number|no\.?|#)?\s*[:\-]?\s*(?=[A-Z0-9\-/]*\d)([A-Z0-9][A-Z0-9\-/]{3,})", re.I)    # must contain a digit


def claims(text):
    m = DATE.search(text)
    ce = None
    if m:
        if m.group(1):
            mo, yr = int(m.group(1)), int(m.group(2))
        else:
            mo, yr = MON.get(m.group(3).lower()), int(m.group(4))
        if mo and 1 <= mo <= 12:
            yr = yr + 2000 if yr < 100 else yr
            ce = f"{yr:04d}-{mo:02d}"
    b = BATCH.search(text)
    return {"expired": bool(EXPIRED.search(text)), "near": bool(NEAR.search(text)), "claimed_expiry": ce, "claimed_batch": b.group(1).upper() if b else None}


def main():
    out = json.loads(OUT.read_text()) if OUT.exists() else {}
    e = json.loads((HERE / "complaints_export.json").read_text())
    C = {c: i for i, c in enumerate(e["columns"])}
    tickets = sorted({r[C["Ticket ID"]] for r in e["rows"] if r[C["Complaint type"]] == "Expiry" and r[C["Ticket ID"]] and r[C["In scope"]] == "Yes"})
    todo = [t for t in tickets if "--all" in sys.argv or t not in out]
    for i, tn in enumerate(todo):
        for k in range(4):
            try:
                hit = next((h for h in desk_get("/tickets/search", {"ticketNumber": tn, "limit": 1}).get("data", []) if str(h["ticketNumber"]) == str(tn)), None)
                break
            except Exception:
                time.sleep(2 * (k + 1))
                hit = None
        if hit is None:
            print("not found", tn)
            continue
        text = re.sub(r"<[^>]+>", " ", (hit.get("subject") or "") + " " + (hit.get("description") or ""))
        out[tn] = claims(text)
    OUT.write_text(json.dumps(out, separators=(",", ":"), sort_keys=True))
    print(f"{len(todo)} scanned, {len(out)} stored; expired {sum(v['expired'] for v in out.values())}, near {sum(v['near'] for v in out.values())}, "
          f"claimed expiry {sum(bool(v['claimed_expiry']) for v in out.values())}, claimed batch {sum(bool(v['claimed_batch']) for v in out.values())}")


if __name__ == "__main__":
    main()
