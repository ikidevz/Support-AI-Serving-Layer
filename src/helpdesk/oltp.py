"""Helpdesk OLTP: schema, initial load, and the daily simulator (blueprint 8.6, scripts 02 and 04).

The OLTP database is the 'business'. The truth files hold what really happened; `advance_to` plays truth into the
database up to a simulated instant, so tickets are created, replied to and resolved over the simulated days and
`updated_at` carries the real event time. The simulator then adds the day's operational noise:
duplicates (D-D02), customer erasure (D-D12), same-timestamp bulk update (D-D13), late commits (D-D14).
"""
from __future__ import annotations

from datetime import datetime, timedelta

import polars as pl

from ..generate.defects import inject_text_defects, make_duplicate
from ..ledger import DefectLedger
from ..pg import connect, ensure_database
from ..settings import ROOT, Names, Settings, profile, rng


def load_truth(s: Settings, name: str) -> list[dict]:
    return pl.read_parquet(s.path("fixtures", "truth", f"{name}.parquet")).to_dicts()


def _ts(v):
    return v if isinstance(v, datetime) else None


def visible_state(t: dict, msgs: list[dict], as_of: datetime) -> dict:
    """Ticket row as the OLTP system would show it at `as_of`."""
    resolved = t["resolved_at"] is not None and t["resolved_at"] <= as_of
    has_agent = any(m["author_type"] == "agent" and m["created_at"] <= as_of for m in msgs)
    if t["status"] in ("resolved", "closed"):
        status = t["status"] if resolved else ("pending" if has_agent else "open")
    else:
        status = t["status"] if has_agent or t["status"] == "open" else "open"
    return {"status": status, "resolved_at": t["resolved_at"] if resolved else None,
            "satisfaction_rating": t["satisfaction_rating"] if resolved else None,
            "agent_id": t["agent_id"] if has_agent or resolved else None}


def create_schema(s: Settings) -> None:
    ensure_database(Names(s).oltp_db)
    with connect(Names(s).oltp_db, role="helpdesk") as c:
        c.execute((ROOT / "sql" / "helpdesk_oltp.sql").read_text())


def initial_load(s: Settings, ledger: DefectLedger) -> dict:
    """Script 02: customers, agents and the first 60% of tickets and messages, with text defects applied."""
    create_schema(s)
    customers, agents = load_truth(s, "customers"), load_truth(s, "agents")
    cap = s.day_start(0) - timedelta(minutes=1)
    with connect(Names(s).oltp_db, role="helpdesk") as c:
        cur = c.cursor()
        for x in customers:
            cur.execute("INSERT INTO helpdesk.customer VALUES (%s,%s,%s,%s,%s,%s,NULL,%s,%s)",
                        (x["customer_id"], x["first_name"], x["last_name"], x["email_address"], x["phone"],
                         x["plan_tier"], x["created_at"], x["created_at"]))
        for x in agents:
            cur.execute("INSERT INTO helpdesk.agent VALUES (%s,%s,%s,%s,%s,%s,%s)",
                        (x["agent_id"], x["full_name"], x["username"], x["email_address"], x["team"],
                         s.day_start(0) - timedelta(days=400), s.day_start(0) - timedelta(days=400)))
        c.commit()
    stats = advance_to(s, cap, None, ledger, day=0)
    return {"customers": len(customers), **stats}


def advance_to(s: Settings, as_of: datetime, prev: datetime | None, ledger: DefectLedger, day: int) -> dict:
    """Play truth into the OLTP database for the window (prev, as_of]."""
    tickets = load_truth(s, "tickets")
    messages = load_truth(s, "messages")
    by_ticket: dict[int, list[dict]] = {}
    for m in messages:
        by_ticket.setdefault(m["ticket_id"], []).append(m)
    n_new_t = n_new_m = n_upd = 0
    new_msg_rows: list[tuple] = []
    with connect(Names(s).oltp_db, role="helpdesk") as c:
        cur = c.cursor()
        existing = {r[0]: r for r in cur.execute("SELECT ticket_id, status, resolved_at FROM helpdesk.ticket")}
        existing_msgs = {r[0] for r in cur.execute("SELECT message_id FROM helpdesk.ticket_message")}
        for t in tickets:
            if t["created_at"] > as_of:
                continue
            ms = sorted(by_ticket[t["ticket_id"]], key=lambda m: m["message_id"])
            vs = visible_state(t, ms, as_of)
            cap_t = lambda x: min(x, as_of) if x else x  # noqa: E731  (clamp to the simulated instant)
            event_times = [t["created_at"]] + [m["created_at"] for m in ms if prev is None or m["created_at"] > prev]
            if vs["resolved_at"]:
                event_times.append(vs["resolved_at"])
            updated = cap_t(max(x for x in event_times if x <= as_of))
            if t["ticket_id"] not in existing:
                cur.execute("INSERT INTO helpdesk.ticket VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                            (t["ticket_id"], t["customer_id"], vs["agent_id"], t["subject"], vs["status"], t["priority"],
                             t["category"], t["product"], t["app_version"], t["operating_system"], t["browser"],
                             t["error_message"], vs["resolved_at"], vs["satisfaction_rating"], t["created_at"], updated))
                n_new_t += 1
            else:
                old_status, old_res = existing[t["ticket_id"]][1], existing[t["ticket_id"]][2]
                if old_status != vs["status"] or old_res != vs["resolved_at"]:
                    cur.execute("UPDATE helpdesk.ticket SET status=%s, resolved_at=%s, satisfaction_rating=%s, agent_id=%s,"
                                " updated_at=%s WHERE ticket_id=%s",
                                (vs["status"], vs["resolved_at"], vs["satisfaction_rating"], vs["agent_id"], updated,
                                 t["ticket_id"]))
                    n_upd += 1
            for m in ms:
                if m["created_at"] <= as_of and m["message_id"] not in existing_msgs:
                    body = inject_text_defects(s, m, day, ledger)
                    new_msg_rows.append((m["message_id"], m["ticket_id"], m["author_type"], m["author_id"], body,
                                         False, m["created_at"], m["created_at"]))
        for row in sorted(new_msg_rows, key=lambda r: r[0]):
            cur.execute("INSERT INTO helpdesk.ticket_message VALUES (%s,%s,%s,%s,%s,%s,%s,%s)", row)
        n_new_m = len(new_msg_rows)
        c.commit()
        tcount = cur.execute("SELECT count(*) FROM helpdesk.ticket").fetchone()[0]
        mcount = cur.execute("SELECT count(*) FROM helpdesk.ticket_message").fetchone()[0]
    return {"new_tickets": n_new_t, "new_messages": n_new_m, "updated_tickets": n_upd,
            "tickets_total": tcount, "messages_total": mcount}


def simulate_day(s: Settings, day: int, ledger: DefectLedger) -> dict:
    """Script 04 (database part): the day's business plus D-D02, D-D12, D-D13, D-D14."""
    prev = s.day_end(day - 1) if day > 1 else s.day_start(0) - timedelta(minutes=1)
    as_of = s.day_end(day)
    with connect(Names(s).oltp_db, role="helpdesk") as c:
        # late commits are back-dated relative to the MESSAGE table's own watermark (that is the table they are extracted from)
        w_prev = c.execute("SELECT max(updated_at) FROM helpdesk.ticket_message").fetchone()[0]
    stats = advance_to(s, as_of, prev, ledger, day)
    out = dict(stats, duplicates=0, erasures=0, late_commits=0, bulk_updates=0)
    if not s.defects_on:
        return out
    r = rng(s.seed, "sim-day", day)
    with connect(Names(s).oltp_db, role="helpdesk") as c:
        cur = c.cursor()
        # D-D02 duplicates: 3% of today's new tickets are re-submitted
        today = [row for row in cur.execute(
            "SELECT t.ticket_id FROM helpdesk.ticket t WHERE t.created_at > %s AND t.created_at <= %s AND t.ticket_id < 100000",
            (prev, as_of)).fetchall()]
        truth_t = {t["ticket_id"]: t for t in load_truth(s, "tickets")}
        truth_m = {m["ticket_id"]: m for m in load_truth(s, "messages") if m["kind"] == "opening"}
        n_dup = max(1, int(0.03 * len(today))) if today else 0
        for (tid,) in r.sample(today, min(n_dup, len(today))):
            nt, nm = make_duplicate(s, truth_t[tid], truth_m[tid], day, ledger, as_of)
            cur.execute("INSERT INTO helpdesk.ticket VALUES (%s,%s,NULL,%s,'open',%s,%s,%s,%s,%s,%s,%s,NULL,NULL,%s,%s)",
                        (nt["ticket_id"], nt["customer_id"], nt["subject"], nt["priority"], nt["category"], nt["product"],
                         nt["app_version"], nt["operating_system"], nt["browser"], nt["error_message"],
                         nt["created_at"], nt["created_at"]))
            cur.execute("INSERT INTO helpdesk.ticket_message VALUES (%s,%s,'customer',%s,%s,false,%s,%s)",
                        (nm["message_id"], nm["ticket_id"], nm["author_id"], nm["body"], nm["created_at"], nm["created_at"]))
            out["duplicates"] += 1
        # D-D12 erasure request after indexing: at least one customer per day
        n_er = max(1, int(0.002 * profile(s)["customers"]))
        cands = [x[0] for x in cur.execute(
            "SELECT DISTINCT c.customer_id FROM helpdesk.customer c JOIN helpdesk.ticket t USING (customer_id) "
            "WHERE c.erased_at IS NULL AND t.status IN ('resolved','closed') AND t.created_at < %s ORDER BY 1", (prev,))]
        when = s.day_start(day) + timedelta(hours=13)
        for cid in r.sample(cands, min(n_er, len(cands))):
            cur.execute("UPDATE helpdesk.customer SET erased_at=%s, first_name='', last_name='', email_address=NULL, phone=NULL,"
                        " updated_at=%s WHERE customer_id=%s", (when, when, cid))
            cur.execute("UPDATE helpdesk.ticket_message SET redacted=true, updated_at=%s WHERE ticket_id IN "
                        "(SELECT ticket_id FROM helpdesk.ticket WHERE customer_id=%s)", (when, cid))
            cur.execute("UPDATE helpdesk.ticket SET updated_at=%s WHERE customer_id=%s", (when, cid))
            ledger.add("D-D12", day, "customer", cid, "removable", "erased", erased_at=when.isoformat())
            out["erasures"] += 1
        # D-D13 same-timestamp bulk update of 2% of tickets
        stamp = s.day_start(day) + timedelta(hours=12, minutes=30)
        ids = [x[0] for x in cur.execute("SELECT ticket_id FROM helpdesk.ticket WHERE created_at <= %s ORDER BY ticket_id", (stamp,))]
        for tid in r.sample(ids, max(1, int(0.02 * len(ids)))):
            cur.execute("UPDATE helpdesk.ticket SET priority=priority, updated_at=%s WHERE ticket_id=%s", (stamp, tid))
            ledger.add("D-D13", day, "ticket", tid, "recoverable", "normalized", updated_at=stamp.isoformat())
            out["bulk_updates"] += 1
        # D-D14 late-committed changes: updated_at falls 1-10 minutes BEFORE the previous watermark
        late_ids = [x[0] for x in cur.execute(
            "SELECT message_id FROM helpdesk.ticket_message WHERE created_at > %s AND created_at <= %s ORDER BY 1", (prev, as_of))]
        for mid in r.sample(late_ids, max(1, int(0.005 * len(late_ids)))) if late_ids else []:
            late = w_prev - timedelta(minutes=r.randint(1, 10))
            cur.execute("UPDATE helpdesk.ticket_message SET updated_at=%s WHERE message_id=%s", (late, mid))
            ledger.add("D-D14", day, "message", mid, "recoverable", "normalized", updated_at=late.isoformat())
            out["late_commits"] += 1
        c.commit()
    return out
