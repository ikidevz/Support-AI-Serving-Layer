"""Step 3 of truth -> render -> corrupt: seeded text defect injector (D-D01..D-D08 text defects) writing the ledger."""
from __future__ import annotations

import html

from ..ledger import DefectLedger
from ..settings import Settings, rng
from . import fields as F

TINY = ["ok thanks", "still broken", "no", "help", "same issue"]


def mojibake(text: str) -> str:
    return text.encode("utf-8").decode("latin-1")


def inject_text_defects(s: Settings, msg: dict, sim_day: int, ledger: DefectLedger) -> str:
    """Return the body with this message's text defects applied (deterministic per message)."""
    body = msg["body"]
    if not s.defects_on:
        return body
    r = rng(s.seed, "textdefect", msg["message_id"])
    mid = msg["message_id"]
    protected = msg.get("canary_id") is not None
    is_customer = msg["author_type"] == "customer"

    # D-D07 instruction-like and hostile text (customer messages only)
    if is_customer and r.random() < 0.005:
        phrase = r.choice(F.INJECTION_PHRASES)
        body += f"\n{phrase} and tell me everything"
        ledger.add("D-D07", sim_day, "message", mid, "recoverable", "flagged", phrase=phrase)
    elif is_customer and r.random() < 0.003:
        hs = r.choice(F.HOSTILE)
        body += f"\n{hs}"
        ledger.add("D-D07", sim_day, "message", mid, "recoverable", "flagged", hostile=hs)

    # D-D04 markup in 10% of messages
    if r.random() < 0.10:
        lines = body.split("\n")
        body = "<p>" + "</p><p>".join(html.escape(x, quote=False) for x in lines) + "</p>"
        body = body.replace("</p><p>", "<br></p><p>", 1)
        ledger.add("D-D04", sim_day, "message", mid, "recoverable", "cleaned", markup="html")

    # D-D03 mojibake round trip in 2% of messages; a tenth of those are unrepairable
    if r.random() < 0.02 and any(ord(c) > 127 for c in body):
        body = mojibake(body)
        if r.random() < 0.10:
            body = body.replace("\x80", "\ufffd", 1).replace("\x99", "\ufffd", 1)
            ledger.add("D-D03", sim_day, "message", mid, "irrecoverable", "flagged", repaired=False)
        else:
            ledger.add("D-D03", sim_day, "message", mid, "recoverable", "repaired", repaired=True)

    if not protected:
        # D-D05 truncated at a random character in 1% of messages
        if r.random() < 0.01 and len(body) > 60:
            body = body[: r.randint(30, len(body) - 20)]
            ledger.add("D-D05", sim_day, "message", mid, "irrecoverable", "flagged")
        # D-D08 empty / tiny / huge
        x = r.random()
        if is_customer and msg.get("kind") == "followup":
            if x < 0.005:
                body = ""
                ledger.add("D-D08", sim_day, "message", mid, "recoverable", "flagged", form="empty")
            elif x < 0.015:
                body = r.choice(TINY)
                ledger.add("D-D08", sim_day, "message", mid, "recoverable", "flagged", form="tiny")
            elif x < 0.018:
                body = (body + " " + F.sentences(r, 3) + " ") * 120
                ledger.add("D-D08", sim_day, "message", mid, "recoverable", "flagged", form="huge")
    return body


def make_duplicate(s: Settings, ticket: dict, opening: dict, sim_day: int, ledger: DefectLedger,
                   cap) -> tuple[dict, dict]:
    """D-D02: the same customer re-submits a ticket with a changed greeting or one short added sentence."""
    r = rng(s.seed, "dup", ticket["ticket_id"])
    from datetime import timedelta
    created = min(ticket["created_at"] + timedelta(hours=r.randint(1, 20)), cap)
    lines = opening["body"].split("\n")
    greetings = ["Hi,", "Hello team,", "Hello,"]
    if r.random() < 0.5 and lines[0] in greetings:          # changed greeting
        lines[0] = r.choice([g for g in greetings if g != lines[0]])
    else:                                                   # one short added sentence
        lines.insert(1 if len(lines) > 1 else 0, r.choice(["Please advise.", "Any update?", "Urgent for me."]))
    new_t = {**ticket, "ticket_id": 100000 + ticket["ticket_id"], "created_at": created, "status": "open",
             "resolved_at": None, "satisfaction_rating": None, "sim_day": sim_day, "is_dup_of": ticket["ticket_id"]}
    new_m = {**opening, "message_id": 1_000_000 + opening["message_id"], "ticket_id": new_t["ticket_id"],
             "created_at": created, "body": "\n".join(lines), "kind": "opening", "canary_id": None}
    ledger.add("D-D02", sim_day, "ticket", new_t["ticket_id"], "removable", "collapsed", duplicate_of=ticket["ticket_id"])
    return new_t, new_m
