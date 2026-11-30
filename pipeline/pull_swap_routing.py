"""
Routing signals for the swap-case tickets -> zoho_raw90/swap_ticket_routing.json
  {ticket_id: {"dependency": current cf_dependency, "dependency_ever": [all values it ever had],
               "tags_now": [...], "tags_ever": [...]}}
Why: "Dependency not marked" in the investigation funnel means the ticket was never routed to the Warehouse. The
Dependency field is the primary signal; ticket TAGS (e.g. "blr wh", "logistics") are the fallback, read from the
current tags and from the ticket History (TagsAdded / TagsRemoved events, so a tag later removed still counts).
Only labels are stored - no comment text. Run before build_swap.py.
"""
import json
from build_swap import HERE, select_tickets

OUT = HERE / "zoho_raw90/swap_ticket_routing.json"


def main():
    from pull_ticket_routing import fetch_routing
    tickets, _ = select_tickets()
    out = json.loads(OUT.read_text()) if OUT.exists() else {}
    # INCREMENTAL (2026-11-30): routing history of an older ticket does not change; re-fetch only tickets already stored if they are among the newest ~400
    # ticket numbers (roughly the last 3 days, where a Dependency / tag is still being set) and always fetch tickets not stored yet.
    newest = max(int(t) for t in tickets) if tickets else 0
    todo = [tn for tn in sorted(tickets) if tn not in out or int(tn) > newest - 400]
    for n, tn in enumerate(todo):
        res = fetch_routing(tn)
        if res:
            out[tn] = res
        if n % 50 == 49:
            OUT.write_text(json.dumps(out, separators=(",", ":")))     # checkpoint: a stopped run keeps its work
    OUT.write_text(json.dumps(out, separators=(",", ":")))
    print(len(out), "tickets")


if __name__ == "__main__":
    main()
