"""OLTP -> OLAP reconciliation (script 18). Compares the source system with every downstream layer, by count AND by content,
and explains every difference. Independent of the pipeline's own gates: it reads the OLTP database directly."""
from __future__ import annotations

import json
from dataclasses import dataclass

from .masking import ERASED
from .pg import connect
from .pipeline.silver import latest


@dataclass
class Check:
    name: str
    expected: object
    observed: object
    ok: bool
    note: str = ""


def _eq(name, expected, observed, note=""):
    return Check(name, expected, observed, expected == observed, note)


def reconcile(ctx) -> list[Check]:
    s, n, lake = ctx.s, ctx.names, ctx.lake
    B = lambda t, sch="helpdesk": n.fq("bronze", sch, t)  # noqa: E731
    S = lambda sch, t: n.fq("silver", sch, t)  # noqa: E731
    G = lambda sch, t: n.fq("gold", sch, t)  # noqa: E731
    out: list[Check] = []

    # ------------------------------------------------------------------ source of truth
    with connect(n.oltp_db) as c:
        o_cust = {r[0]: r for r in c.execute("SELECT customer_id, erased_at, plan_tier FROM helpdesk.customer")}
        o_agent = {r[0] for r in c.execute("SELECT agent_id FROM helpdesk.agent")}
        o_tick = {r[0]: r for r in c.execute("SELECT ticket_id, status, resolved_at, priority, category, product, customer_id FROM helpdesk.ticket")}
        o_msg = {r[0]: r for r in c.execute("SELECT message_id, ticket_id, body FROM helpdesk.ticket_message")}
    deferred_p = s.path("state", "deferred_tickets.json")
    transit = set(json.loads(deferred_p.read_text())) if deferred_p.exists() else set()
    erased_cust = {k for k, r in o_cust.items() if r[1] is not None}
    erased_tickets = {t for t, r in o_tick.items() if r[6] in erased_cust}

    # ------------------------------------------------------------------ bronze: counts and content
    b_cust = {r["customer_id"]: r for r in latest(lake.query(f"SELECT * FROM {B('customer')}"), ("customer_id",), ("updated_at", "_ingest_ts"))}
    b_agent = {r["agent_id"] for r in lake.query(f"SELECT agent_id FROM {B('agent')}")}
    b_tick = {r["ticket_id"]: r for r in latest(lake.query(f"SELECT * FROM {B('ticket')}"), ("ticket_id",), ("updated_at", "_ingest_ts"))}
    b_msg = {r["message_id"]: r for r in latest(lake.query(f"SELECT * FROM {B('ticket_message')}"), ("message_id",), ("updated_at", "_ingest_ts"))}

    out.append(_eq("customers: OLTP ids == bronze ids", set(o_cust), set(b_cust)))
    out.append(_eq("agents: OLTP ids == bronze ids", o_agent, b_agent))
    out.append(_eq("tickets: only rows held in transit (D-D09) are missing from bronze", transit, set(o_tick) - set(b_tick),
                   f"{len(transit)} in transit"))
    out.append(_eq("tickets: no ticket exists in bronze that OLTP lacks", set(), set(b_tick) - set(o_tick)))
    bad = [t for t in b_tick if (b_tick[t]["status"], b_tick[t]["resolved_at"], b_tick[t]["priority"], b_tick[t]["category"], b_tick[t]["product"])
           != tuple(o_tick[t][1:6])]
    out.append(_eq("tickets: status, resolved_at, priority, category, product identical to OLTP (content parity)", 0, len(bad)))
    out.append(_eq("messages: every OLTP message reached bronze (catches lost late commits, D-D14)", set(), set(o_msg) - set(b_msg),
                   "missing ids" if set(o_msg) - set(b_msg) else ""))
    mism = [m for m in b_msg if m in o_msg and ((b_msg[m]["body"] != ERASED and b_msg[m]["body"] != o_msg[m][2])
                                                or (b_msg[m]["body"] == ERASED and o_msg[m][1] not in erased_tickets))]
    out.append(_eq("messages: bronze body identical to OLTP body (erased tickets excepted)", 0, len(mism)))
    out.append(_eq("messages: every erased customer's messages are redacted in bronze", 0,
                   sum(1 for m, r in b_msg.items() if o_msg.get(m) and o_msg[m][1] in erased_tickets and r["body"] != ERASED)))

    # ------------------------------------------------------------------ silver: nothing silently disappears
    s_cust = lake.query(f"SELECT is_erased FROM {S('support', 'customer')}")
    out.append(_eq("customers: silver rows == bronze customers", len(b_cust), len(s_cust)))
    out.append(_eq("customers: silver erased flags == OLTP erasures", len(erased_cust), sum(1 for r in s_cust if r["is_erased"])))
    s_tick = lake.query(f"SELECT ticket_id, is_duplicate, is_erased, status, resolved_at FROM {S('support', 'ticket')}")
    rej = lake.query(f"SELECT source_table, reason_code, status, key FROM {S('ops', 'reject')}")
    rej_t = sum(1 for r in rej if r["source_table"].endswith(".ticket"))
    out.append(_eq("tickets: silver + rejected == bronze tickets", len(b_tick), len(s_tick) + rej_t))
    s_msg = lake.query(f"SELECT message_id, ticket_id, body_clean, quality_flag FROM {S('support', 'ticket_message')}")
    rej_m = [r for r in rej if r["source_table"].endswith(".ticket_message")]
    out.append(_eq("messages: silver + rejected + held == bronze messages", len(b_msg), len(s_msg) + len(rej_m)))
    held_ok = all(int(r["key"]) in b_msg and b_msg[int(r["key"])]["ticket_id"] not in b_tick for r in rej_m if r["reason_code"].startswith("R002"))
    out.append(_eq("messages: every held/orphan message really lacks its ticket in bronze", True, held_ok))
    out.append(_eq("messages: erased tickets' silver bodies are all [ERASED]", 0,
                   sum(1 for r in s_msg if r["ticket_id"] in erased_tickets and r["body_clean"] != ERASED)))
    out.append(_eq("tickets: every silver erased ticket belongs to an erased customer", set(),
                   {r["ticket_id"] for r in s_tick if r["is_erased"]} - erased_tickets))
    out.append(_eq("tickets: every erased customer's ticket is flagged erased in silver", set(),
                   {t for t in erased_tickets if t in b_tick} - {r["ticket_id"] for r in s_tick if r["is_erased"]}))

    # ------------------------------------------------------------------ gold
    g_fct = lake.scalar(f"SELECT count(*) FROM {G('support_analytics', 'fct_ticket')}")
    out.append(_eq("gold fct_ticket == silver tickets that are not duplicates", sum(1 for r in s_tick if not r["is_duplicate"]), g_fct))
    docs = lake.query(f"SELECT document_id, document_type, source_id, quality_ok FROM {G('knowledge_health', 'ai_ready_document')}")
    tdocs = {int(d["source_id"]) for d in docs if d["document_type"] == "resolved_ticket"}
    should = {r["ticket_id"] for r in s_tick if r["status"] in ("resolved", "closed") and not r["is_duplicate"] and not r["is_erased"]}
    out.append(_eq("ai docs: only resolved, non-duplicate, non-erased tickets", set(), tdocs - should))
    msgs_by_t: dict[int, list[dict]] = {}
    for r in sorted(s_msg, key=lambda r: r["message_id"]):
        msgs_by_t.setdefault(r["ticket_id"], []).append(r)
    miss = [t for t in tdocs if not msgs_by_t.get(t)]
    out.append(_eq("ai docs: every ticket document has messages behind it", 0, len(miss)))
    # a 'Problem/Resolution' pair is only meaningful if the first message is the customer's and the last is the agent's
    wrong = 0
    auth = {r["message_id"]: r["author_type"] for r in lake.query(f"SELECT message_id, author_type FROM {S('support', 'ticket_message')}")}
    for t in tdocs:
        ms = msgs_by_t[t]
        if auth[ms[0]["message_id"]] != "customer" or auth[ms[-1]["message_id"]] != "agent" or len(ms) < 3:
            wrong += 1
    out.append(_eq("ai docs: Problem is the ticket's first message and Resolution its final agent message", 0, wrong,
                   "documents whose Problem/Resolution would be the wrong messages"))

    # ------------------------------------------------------------------ platinum
    from .platinum.index import active_version, conn
    with conn(s) as pc:
        v = active_version(pc)
        if v is not None:
            ch_docs = {r[0] for t in ("kb_chunk", "ticket_chunk") for r in pc.execute(f"SELECT DISTINCT document_id FROM serving.{t} WHERE index_version=%s", (v,))}
            ch_tick = {r[0] for r in pc.execute("SELECT DISTINCT ticket_id FROM serving.ticket_chunk")}
        else:
            ch_docs, ch_tick = set(), set()
    out.append(_eq("platinum (active index, built before today's later data): no chunk for a document gold does not hold", set(), ch_docs - {d["document_id"] for d in docs},
                   "run after promoting the latest candidate" if v is None else ""))
    out.append(_eq("platinum: no chunk of any erased ticket in any retained index version", set(), ch_tick & erased_tickets))
    return out


def waterfall(ctx) -> str:
    """Human-readable layer-to-layer counts."""
    lake, n = ctx.lake, ctx.names
    with connect(n.oltp_db) as c:
        ot = c.execute("SELECT count(*) FROM helpdesk.ticket").fetchone()[0]
        om = c.execute("SELECT count(*) FROM helpdesk.ticket_message").fetchone()[0]
    q = lake.scalar
    rows = [("OLTP tickets", ot), ("bronze ticket rows (all versions)", q(f"SELECT count(*) FROM {n.fq('bronze', 'helpdesk', 'ticket')}")),
            ("silver tickets", q(f"SELECT count(*) FROM {n.fq('silver', 'support', 'ticket')}")),
            ("  of which duplicates", q(f"SELECT count(*) FROM {n.fq('silver', 'support', 'ticket')} WHERE is_duplicate")),
            ("gold fct_ticket", q(f"SELECT count(*) FROM {n.fq('gold', 'support_analytics', 'fct_ticket')}")),
            ("gold resolved-ticket documents", q(f"SELECT count(*) FROM {n.fq('gold', 'knowledge_health', 'ai_ready_document')} WHERE document_type='resolved_ticket'")),
            ("OLTP messages", om), ("bronze message rows (all versions)", q(f"SELECT count(*) FROM {n.fq('bronze', 'helpdesk', 'ticket_message')}")),
            ("silver messages", q(f"SELECT count(*) FROM {n.fq('silver', 'support', 'ticket_message')}")),
            ("silver rejects/held", q(f"SELECT count(*) FROM {n.fq('silver', 'ops', 'reject')}"))]
    return "\n".join(f"  {k:<40} {v:>8,}" for k, v in rows)
