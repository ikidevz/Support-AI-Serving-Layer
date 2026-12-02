"""Silver: clean, deduplicate, mask, conform. Rebuilt by business key on every run (script 08)."""
from __future__ import annotations

import hashlib
import json
from datetime import date

from ..generate.topic_bank import load_bank
from ..masking import ERASED, fake_name, hmac_hex, mask_text
from ..quality.dedup import find_duplicates
from ..settings import ROOT
from .bronze import erased_customers
from .clean import clean_article, clean_message, injection_flag, quality

VOCAB = {"status": {"open", "pending", "resolved", "closed"}, "priority": {"low", "normal", "high", "urgent"},
         "author_type": {"customer", "agent"}}


def row_hash(d: dict) -> str:
    return hashlib.sha256(json.dumps(d, default=str, sort_keys=True).encode()).hexdigest()


def latest(rows: list[dict], key: tuple, order: tuple) -> list[dict]:
    best: dict = {}
    for r in sorted(rows, key=lambda r: tuple(r[o] for o in order)):
        best[tuple(r[k] for k in key)] = r
    return list(best.values())


def build_silver(ctx) -> dict:
    s, lake, names = ctx.s, ctx.lake, ctx.names
    salt = s.masking_salt
    now = ctx.sim_now
    bid = ctx.batch
    B = lambda sch, t: names.fq("bronze", sch, t)  # noqa: E731
    S = lambda sch, t: names.fq("silver", sch, t)  # noqa: E731
    lake.run_sql_file(ROOT / "sql" / "lake" / "silver.sql")

    def rows(sch, t):
        return lake.query(f"SELECT * FROM {B(sch, t)}")

    stats: dict = {}
    rejects: dict[tuple, dict] = {}                       # (source_table, key, reason) -> row

    def reject(source, key, reason, status, payload):
        rejects[(source, str(key), reason)] = {"source_table": source, "key": str(key), "reason_code": reason,
                                               "status": status, "payload": json.dumps(payload, default=str)}

    # ---- previous rejects (to keep first_seen_batch of held rows)
    prev = {(r["source_table"], r["key"], r["reason_code"]): r for r in lake.query(f"SELECT * FROM {S('ops', 'reject')}")}

    erased_ids = set(erased_customers(ctx))
    # ---- customers / agents (latest version per key)
    cust = latest(rows("helpdesk", "customer"), ("customer_id",), ("updated_at", "_ingest_ts"))
    agents = latest(rows("helpdesk", "agent"), ("agent_id",), ("updated_at", "_ingest_ts"))
    cust_rows = []
    for c in cust:
        d = {"customer_key": hmac_hex(salt, c["customer_id"]), "plan_tier": c["plan_tier"],
             "is_erased": c["customer_id"] in erased_ids or c["erased_at"] is not None, "created_at": c["created_at"]}
        cust_rows.append({**d, "_batch_id": bid, "_processed_at": now, "_row_hash": row_hash(d)})
    agent_rows = []
    for a in agents:
        d = {"agent_id": a["agent_id"], "full_name": fake_name(s.seed, a["full_name"]),
             "username_hash": hmac_hex(salt, a["username"]), "team": a["team"]}
        agent_rows.append({**d, "_batch_id": bid, "_processed_at": now, "_row_hash": row_hash(d)})

    # ---- tickets
    tickets = latest(rows("helpdesk", "ticket"), ("ticket_id",), ("updated_at", "_ingest_ts"))
    tmap = {t["ticket_id"]: t for t in tickets}
    msgs_all = latest(rows("helpdesk", "ticket_message"), ("message_id",), ("updated_at", "_ingest_ts"))

    # ---- messages: clean, mask, flag; orphans held then rejected
    day = ctx.day
    msg_rows, cleaned_open = [], {}
    n_held = n_rej = 0
    for m in sorted(msgs_all, key=lambda m: m["message_id"]):
        t = tmap.get(m["ticket_id"])
        if t is None:                                                      # R002 orphan
            k = ("bronze.helpdesk.ticket_message", str(m["message_id"]), "R002_ORPHAN_REFERENCE")
            first = prev.get(k, {}).get("first_seen_batch", bid)
            held_runs = day - int(first[1:4])
            status = "held" if held_runs <= s.grace_runs else "rejected"
            n_held += status == "held"
            n_rej += status == "rejected"
            r = {"source_table": k[0], "key": k[1], "reason_code": k[2], "status": status,
                 "payload": json.dumps({"ticket_id": m["ticket_id"]}), "first_seen_batch": first}
            rejects[k] = r
            continue
        if m["body"] is None or m["author_type"] not in VOCAB["author_type"]:
            reject("bronze.helpdesk.ticket_message", m["message_id"],
                   "R001_NULL_REQUIRED" if m["body"] is None else "R004_BAD_VALUE", "rejected", {})
            n_rej += 1
            continue
        erased = t["customer_id"] in erased_ids
        if erased:
            body, flag, inj = ERASED, "ok", False
        else:
            body, info = clean_message(m["body"], m["author_type"])
            if body is None:
                reject("bronze.helpdesk.ticket_message", m["message_id"], info["reason"], "rejected", {})
                n_rej += 1
                continue
            flag, body = quality(body)
            inj = injection_flag(body)
        d = {"message_id": m["message_id"], "ticket_id": m["ticket_id"], "author_type": m["author_type"],
             "body_clean": body, "body_length_chars": len(body), "quality_flag": flag, "injection_flag": inj,
             "created_at": m["created_at"]}
        msg_rows.append({**d, "_batch_id": bid, "_processed_at": now, "_row_hash": row_hash(d)})
        if m["author_type"] == "customer" and not erased and m["ticket_id"] not in cleaned_open:
            cleaned_open[m["ticket_id"]] = body                             # first customer message = opening
    stats["messages"], stats["held"], stats["rejected"] = len(msg_rows), n_held, n_rej

    # ---- near duplicates
    dup = find_duplicates([t for t in tickets if t["customer_id"] not in erased_ids], cleaned_open, s.near_duplicate_ratio)
    stats["duplicates"] = sum(1 for v in dup.values() if v["is_duplicate"])

    ticket_rows = []
    for t in tickets:
        erased = t["customer_id"] in erased_ids
        hrs = None
        if t["resolved_at"] is not None:
            hrs = round((t["resolved_at"] - t["created_at"]).total_seconds() / 3600, 2)
        dd = dup.get(t["ticket_id"], {})
        if t["status"] not in VOCAB["status"] or t["priority"] not in VOCAB["priority"]:
            reject("bronze.helpdesk.ticket", t["ticket_id"], "R004_BAD_VALUE", "rejected", {})
            continue
        subject = ERASED if erased else mask_text(clean_article(t["subject"]))[0]
        d = {"ticket_id": t["ticket_id"], "customer_key": hmac_hex(salt, t["customer_id"]), "agent_id": t["agent_id"],
             "subject_clean": subject, "status": t["status"], "priority": t["priority"], "topic_id": t["category"],
             "product": t["product"], "app_version": t["app_version"], "operating_system": t["operating_system"],
             "browser": t["browser"], "error_message": t["error_message"], "created_at": t["created_at"],
             "resolved_at": t["resolved_at"], "resolution_hours": hrs, "satisfaction_rating": t["satisfaction_rating"],
             "duplicate_cluster_id": dd.get("cluster_id"), "is_duplicate": bool(dd.get("is_duplicate", False)),
             "is_erased": erased}
        ticket_rows.append({**d, "_batch_id": bid, "_processed_at": now, "_row_hash": row_hash(d)})

    # ---- knowledge
    topics = sorted(load_bank(), key=lambda t: -len(t.title))
    arts = {a["article_id"]: a for a in latest(rows("knowledge_base", "article"), ("article_id",), ("_ingest_ts",))}
    vers = latest(rows("knowledge_base", "article_version"), ("article_id", "version"), ("_ingest_ts",))
    cur: dict[int, int] = {}
    for v in vers:
        if v["status"] == "published" and v["version"] > cur.get(v["article_id"], 0):
            cur[v["article_id"]] = v["version"]
    ver_rows = []
    for v in vers:
        a = arts.get(v["article_id"], {})
        body = clean_article(v["body"])
        title = v["title"]
        topic = next((t.id for t in topics if title.startswith(t.title)), None)
        d = {"article_id": v["article_id"], "version": v["version"], "title": title, "product": a.get("product"),
             "topic_id": topic, "tags": a.get("tags") or [], "status": v["status"],
             "is_current": cur.get(v["article_id"]) == v["version"], "published_on": v["published_on"],
             "deprecated_on": v["deprecated_on"], "applies_from_release": v["applies_from_release"],
             "applies_to_release": v["applies_to_release"], "body_clean": body, "injection_flag": injection_flag(body)}
        ver_rows.append({**d, "_batch_id": bid, "_processed_at": now, "_row_hash": row_hash(d)})
    stats["article_versions"] = len(ver_rows)

    def ins(table, rs, inputs):
        if rs:
            cols = list(rs[0].keys())
            lake.insert(S(*table), cols, [[r[c] for c in cols] for r in rs])
        ctx.lineage("silver", S(*table), inputs, len(rs))
        return len(rs)

    ins(("support", "customer"), cust_rows, [B("helpdesk", "customer")])
    ins(("support", "agent"), agent_rows, [B("helpdesk", "agent")])
    ins(("support", "ticket"), ticket_rows, [B("helpdesk", "ticket"), B("helpdesk", "ticket_message")])
    ins(("support", "ticket_message"), msg_rows, [B("helpdesk", "ticket_message"), B("helpdesk", "ticket")])
    ins(("knowledge", "article_version"), ver_rows, [B("knowledge_base", "article_version"), B("knowledge_base", "article")])
    lake.execute(f"INSERT INTO {S('knowledge', 'article_current')} SELECT * FROM {S('knowledge', 'article_version')} WHERE is_current")
    ctx.lineage("silver", S("knowledge", "article_current"), [S("knowledge", "article_version")], lake.count(S("knowledge", "article_current")))
    for t, sch in (("product", "product"), ("release", "product"), ("topic", "product")):
        br = latest(rows("product_catalog", t), tuple({"product": ("product_id",), "release": ("release_id",), "topic": ("topic_id",)}[t]), ("_ingest_ts",))
        out = []
        for r in br:
            d = {k: v for k, v in r.items() if not k.startswith("_")}
            if t == "release":
                d["released_on"] = date.fromisoformat(str(d["released_on"])[:10])
            out.append({**d, "_batch_id": bid, "_processed_at": now, "_row_hash": row_hash(d)})
        ins(("product", t), out, [B("product_catalog", t)])
    # ---- rejects table (rebuilt, first_seen_batch preserved)
    lake.execute(f"DELETE FROM {S('ops', 'reject')}")
    rj = []
    for i, ((src, key, reason), r) in enumerate(sorted(rejects.items()), 1):
        first = r.get("first_seen_batch") or prev.get((src, key, reason), {}).get("first_seen_batch") or bid
        rj.append([i, src, key, reason, r["status"], r["payload"], first, bid])
    if rj:
        lake.insert(S("ops", "reject"), ["reject_id", "source_table", "key", "reason_code", "status", "payload",
                                          "first_seen_batch", "last_seen_batch"], rj)
    # PII gate: any finding blocks (check S-04 repeats this on the stored data)
    stats["tickets"] = len(ticket_rows)
    return stats
