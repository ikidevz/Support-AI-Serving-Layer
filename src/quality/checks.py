"""Quality check catalog (blueprint 10.1): B-04, S-01..S-07, G-01..G-04. Results land in silver ops.dq_results."""
from __future__ import annotations


from ..lake import lit
from ..masking import verify_text
from ..standard.registry import load_registry


def record(ctx, results: list[dict]) -> None:
    t = ctx.names.fq("silver", "ops", "dq_results")
    for r in results:
        ctx.lake.execute(f"INSERT INTO {t} VALUES ({lit(ctx.run_id)},{lit(r['id'])},{lit(r['layer'])},{lit(r['severity'])},"
                         f"{lit(r['passed'])},{lit(str(r['observed']))},{lit(r.get('detail', ''))},{lit(ctx.sim_now)})")


def _res(cid, layer, severity, passed, observed, detail=""):
    return {"id": cid, "layer": layer, "severity": severity, "passed": bool(passed), "observed": observed, "detail": detail}


def silver_checks(ctx) -> list[dict]:
    L, n = ctx.lake, ctx.names
    S = lambda sch, t: n.fq("silver", sch, t)  # noqa: E731
    q = L.scalar
    out = []
    dup = (q(f"SELECT count(*) FROM (SELECT ticket_id FROM {S('support','ticket')} GROUP BY 1 HAVING count(*)>1)")
           + q(f"SELECT count(*) FROM (SELECT message_id FROM {S('support','ticket_message')} GROUP BY 1 HAVING count(*)>1)")
           + q(f"SELECT count(*) FROM (SELECT article_id, version FROM {S('knowledge','article_version')} GROUP BY 1,2 HAVING count(*)>1)"))
    out.append(_res("S-01", "silver", "blocking", dup == 0, dup, "duplicate keys in ticket, ticket_message, article_version"))
    held_old = 0
    for r in L.query(f"SELECT first_seen_batch FROM {S('ops','reject')} WHERE status='held'"):
        if ctx.day - int(r["first_seen_batch"][1:4]) > ctx.s.grace_runs:
            held_old += 1
    out.append(_res("S-02", "silver", "blocking", held_old == 0, held_old, "held orphans older than grace_runs"))
    repl = (q(f"SELECT count(*) FROM {S('support','ticket_message')} WHERE body_clean LIKE '%' || chr(65533) || '%'")
            + q(f"SELECT count(*) FROM {S('knowledge','article_version')} WHERE body_clean LIKE '%' || chr(65533) || '%'"))
    out.append(_res("S-03", "silver", "blocking", repl == 0, repl, "replacement characters left in cleaned text"))
    findings = 0
    for sql in (f"SELECT body_clean AS t FROM {S('support','ticket_message')}", f"SELECT subject_clean AS t FROM {S('support','ticket')}",
                f"SELECT body_clean AS t FROM {S('knowledge','article_version')}"):
        for r in L.query(sql):
            findings += len(verify_text(r["t"] or "", with_iki=True))
    out.append(_res("S-04", "silver", "blocking", findings == 0, findings, "verify findings on masked text"))
    bad = q(f"SELECT count(*) FROM (SELECT article_id FROM {S('knowledge','article_version')} GROUP BY 1 HAVING sum(CASE WHEN is_current THEN 1 ELSE 0 END) <> 1)")
    out.append(_res("S-05", "silver", "blocking", bad == 0, bad, "articles without exactly one current version"))
    badc = q(f"SELECT count(*) FROM (SELECT duplicate_cluster_id FROM {S('support','ticket')} WHERE duplicate_cluster_id IS NOT NULL "
             f"GROUP BY 1 HAVING sum(CASE WHEN NOT is_duplicate THEN 1 ELSE 0 END) <> 1)")
    out.append(_res("S-06", "silver", "blocking", badc == 0, badc, "duplicate clusters without exactly one canonical ticket"))
    reg = {e.key for e in load_registry()}
    missing = [f"{c}.{s}.{t}" for (c, s, t) in L.list_tables() if c == n.catalog("silver") and ("silver", s, t) not in reg]
    out.append(_res("S-07", "silver", "blocking", not missing, len(missing), ",".join(missing)))
    return out


def gold_checks(ctx) -> list[dict]:
    L, n = ctx.lake, ctx.names
    S = lambda sch, t: n.fq("silver", sch, t)  # noqa: E731
    G = lambda sch, t: n.fq("gold", sch, t)  # noqa: E731
    q = L.scalar
    out = []
    a, b = q(f"SELECT count(*) FROM {G('support_analytics','fct_ticket')}"), q(f"SELECT count(*) FROM {S('support','ticket')} WHERE NOT is_duplicate")
    out.append(_res("G-01", "gold", "blocking", a == b, f"{a} vs {b}", "fct_ticket rows equal non-duplicate silver tickets"))
    bad = q(f"SELECT count(*) FROM {G('knowledge_health','ai_ready_document')} d JOIN {S('support','ticket')} t "
            f"ON d.document_type='resolved_ticket' AND d.source_id = CAST(t.ticket_id AS VARCHAR) WHERE t.is_erased OR t.is_duplicate")
    bad += q(f"SELECT count(*) FROM {G('knowledge_health','ai_ready_document')} WHERE quality_ok AND length(trim(text_masked)) = 0")
    out.append(_res("G-02", "gold", "blocking", bad == 0, bad, "erased, duplicate or empty text in ai_ready_document"))
    incomplete = []
    for e in load_registry():
        if e.layer == "gold" and e.schema != "ops":
            if not (e.grain and e.owner_role and e.steward and e.description and e.consumers and e.how_to_use
                    and e.certification == "certified" and not e.contains_pii and not e.caveats and e.freshness_sla_hours is not None):
                incomplete.append(e.table)
    out.append(_res("G-03", "gold", "blocking", not incomplete, len(incomplete), ",".join(incomplete)))
    wrong = q(f"SELECT count(*) FROM {G('knowledge_health','ai_ready_document')} d JOIN "
              f"(SELECT ticket_id, count(*) n, arg_min(author_type, message_id) fa, arg_max(author_type, message_id) la "
              f"FROM {S('support','ticket_message')} GROUP BY ticket_id) m ON d.document_type='resolved_ticket' AND d.source_id = CAST(m.ticket_id AS VARCHAR) "
              f"WHERE m.n < 3 OR m.fa <> 'customer' OR m.la <> 'agent'")
    out.append(_res("G-05", "gold", "blocking", wrong == 0, wrong, "ticket documents whose Problem or Resolution is the wrong message"))
    oob = q(f"SELECT count(*) FROM {G('support_analytics','fct_ticket')} WHERE resolution_hours < 0 OR resolution_hours > 2000")
    out.append(_res("G-04", "gold", "warning", oob == 0, oob, "resolution hours outside 0..2000"))
    return out
