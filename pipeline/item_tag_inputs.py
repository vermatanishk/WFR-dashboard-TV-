"""
Inputs of the item-missing tags (RCA layer) for the orders listed by `refresh_all.py pending` item 2 (zoho_raw90/rca_tags_pending_orders.json) - 2026-11-30.
UNIONS (never overwrites) rows into rca_item_missing_orders.json / rca_item_missing_sku.json / rca_item_missing_inward_sig.json from data we already hold:
  return lines   zoho_raw90/wfr_mq_lines.json  (ClickHouse return items: reason, quantity claimed, order quantity, MDM pack quantity; pull any order that is missing there first)
  pack mapping   ~/Downloads/Pack Quantity & Base Value Changes.xlsx - Sheet1.csv  (header row 7: code, name, new pack qty, base pack qty, Single/Pack)
  GRN rows       zoho_raw90/wfr_grn_store.json  (mdm_grn_po_deltas since 1 Apr per code; a code not in checked_codes must be pulled first)
Order rule (CLAUDE.md): complained SKUs = the order's Incomplete-Order / missing-item return lines; an order with none = 'not identified' (never guessed).
Usage: python3 pipeline/item_tag_inputs.py [pack_mapping.csv]
"""
import csv
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).parent
RAW = HERE / "zoho_raw90"
MISS = re.compile(r"incomplete|missing|item|short|less", re.I)


def load_pack(csv_path):
    rows = list(csv.reader(open(csv_path)))
    out = {}
    for r in rows[7:]:
        if len(r) > 9 and r[1].strip().isdigit():
            try:
                out[int(r[1])] = {"name": r[2], "xl": float(r[6]), "base": float(r[8]), "sp": r[9].strip() or None}
            except ValueError:
                continue
    return out


def main():
    csv_path = sys.argv[1] if len(sys.argv) > 1 else str(Path.home() / "Downloads/Pack Quantity & Base Value Changes.xlsx - Sheet1.csv")
    pack = load_pack(csv_path)
    pend = json.loads((RAW / "rca_tags_pending_orders.json").read_text())
    lines = {}
    for l in json.loads((RAW / "wfr_mq_lines.json").read_text()):
        if l["order_id"] in set(pend) and MISS.search(l["reason"] or "") and l["drug_code"]:
            lines.setdefault(l["order_id"], {})[l["drug_code"]] = l
    orders = json.loads((RAW / "rca_item_missing_orders.json").read_text())
    skus = json.loads((RAW / "rca_item_missing_sku.json").read_text())
    sig = json.loads((RAW / "rca_item_missing_inward_sig.json").read_text())
    grn = json.loads((RAW / "wfr_grn_store.json").read_text())
    have_o = {(x["order_id"], int(x["code"]) if x["code"] == x["code"] and x["code"] is not None else None) for x in orders}
    have_s = {(x["order_id"], x["code"]) for x in skus}
    have_g = {(x["code"], x["grn_qty"], x["open_po_qty"], x["grn_date"]) for x in sig}
    unchecked = set()
    n_o = n_s = n_g = 0
    for o in pend:
        ls = lines.get(o, {})
        if not ls:
            if (o, None) not in have_o and not any(k[0] == o for k in have_o):
                orders.append({"order_id": o, "code": None, "src": "not identified", "short": None, "ordered": None}); n_o += 1
            continue
        for c, l in ls.items():
            if (o, c) not in have_o:
                orders.append({"order_id": o, "code": float(c), "src": "return line", "short": float(l["ret_qty"]) if l["ret_qty"] is not None else None,
                               "ordered": float(l["order_qty"]) if l["order_qty"] is not None else None}); n_o += 1
            if (o, c) in have_s:
                continue
            m = pack.get(c)
            cur = int(l["pack_qty"]) if l.get("pack_qty") is not None else None
            nm = l.get("name") or (m or {}).get("name") or ""
            mm = re.search(r"(\d+)\s*[Xx*]\s*[\d.]", nm)
            conflict = f"Name says {mm.group(1)}x pack, catalog base qty = 1 (single)" if (m and mm and int(mm.group(1)) > 1 and m["base"] == 1) else None
            skus.append({"order_id": o, "code": c, "src": "return line", "name": (m or {}).get("name") or nm, "single_pack": (m or {}).get("sp"),
                         "base_qty": (m or {}).get("base"), "xl_pack_qty": (m or {}).get("xl"), "cur_pack_qty": cur, "f_conflict": conflict,
                         "f_mdm": bool(m and cur is not None and abs(m["xl"] - cur) > 1e-9)}); n_s += 1
            if c not in set(grn["checked_codes"]):
                unchecked.add(c)
            ps = {p for p in ((m or {}).get("xl"), (m or {}).get("base"), cur) if p and p > 1}
            for g in grn["rows"]:
                if g["code"] != c or not g["open_po_qty"] or not g["grn_qty"]:
                    continue
                for p in ps:
                    for r in (g["grn_qty"] / g["open_po_qty"], g["open_po_qty"] / g["grn_qty"]):
                        if abs(r - p) < 1e-9 and (c, g["grn_qty"], g["open_po_qty"], g["grn_date"]) not in have_g:
                            have_g.add((c, g["grn_qty"], g["open_po_qty"], g["grn_date"]))
                            sig.append({"code": c, "grn_qty": g["grn_qty"], "open_po_qty": g["open_po_qty"], "r": float(r), "grn_date": g["grn_date"]}); n_g += 1
    (RAW / "rca_item_missing_orders.json").write_text(json.dumps(orders))
    (RAW / "rca_item_missing_sku.json").write_text(json.dumps(skus))
    (RAW / "rca_item_missing_inward_sig.json").write_text(json.dumps(sig))
    print(f"orders +{n_o}, skus +{n_s}, inward signature rows +{n_g}")
    if unchecked:
        print("GRN not pulled yet for codes (pull mdm_grn_po_deltas since 1 Apr, add to wfr_grn_store.json rows + checked_codes, re-run):", sorted(unchecked))


if __name__ == "__main__":
    main()
