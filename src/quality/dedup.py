"""Near-duplicate tickets (blueprint 9.3.4)."""
from __future__ import annotations

import re
from datetime import timedelta

from rapidfuzz import fuzz

GREETING = re.compile(r"^(hi|hello team|hello)[,.!]?$", re.I)
CLOSING = re.compile(r"^(thanks|thank you)[.!,]?$", re.I)


def normalize(text: str) -> str:
    lines = [x.strip() for x in text.lower().split("\n") if x.strip()]
    lines = [x for x in lines if not GREETING.match(x) and not CLOSING.match(x)]
    return re.sub(r"\s+", " ", " ".join(lines))


def find_duplicates(tickets: list[dict], opening: dict[int, str], ratio: int, window_days: int = 3) -> dict[int, dict]:
    """tickets: dicts with ticket_id, customer_id, product, created_at. Returns ticket_id -> {cluster_id, is_duplicate}
    for every member of a cluster. cluster id = lowest ticket_id; the earlier ticket is canonical."""
    groups: dict[tuple, list[dict]] = {}
    for t in tickets:
        if t["ticket_id"] in opening:
            groups.setdefault((t["customer_id"], t["product"]), []).append(t)
    out: dict[int, dict] = {}
    for g in groups.values():
        g.sort(key=lambda t: (t["created_at"], t["ticket_id"]))
        canon: list[dict] = []
        members: dict[int, list[int]] = {}
        dup_of: dict[int, int] = {}
        for t in g:
            norm = normalize(opening[t["ticket_id"]])
            hit = None
            for c in canon:
                if t["created_at"] - c["created_at"] <= timedelta(days=window_days) and \
                        fuzz.ratio(norm, normalize(opening[c["ticket_id"]])) >= ratio:
                    hit = c
                    break
            if hit is None:
                canon.append(t)
                members[t["ticket_id"]] = [t["ticket_id"]]
            else:
                members[hit["ticket_id"]].append(t["ticket_id"])
                dup_of[t["ticket_id"]] = hit["ticket_id"]
        for cid, ids in members.items():
            if len(ids) > 1:
                cluster = min(ids)
                for i in ids:
                    out[i] = {"cluster_id": cluster, "is_duplicate": i != cid}
    return out
