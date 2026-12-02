"""Evaluation harness (script 13): quality, comparisons, canary scan, PII scan, tier isolation, latency, index lag."""
from __future__ import annotations

import json
import time

import polars as pl

from ..masking import scan_canaries, verify_text
from ..platinum.embed import get_embedder
from ..platinum.index import conn
from ..platinum.search import search
from ..settings import Settings
from . import metrics as M


def load_eval(s: Settings) -> list[dict]:
    return pl.read_parquet(s.path("fixtures", "eval", "eval_set.parquet")).to_dicts()


def load_canaries(s: Settings) -> list[dict]:
    return pl.read_parquet(s.path("fixtures", "ledger", "canary_registry.parquet")).to_dicts()


def evaluate(ctx, version: int) -> dict:
    s = ctx.s
    emb = get_embedder(s)
    ev = load_eval(s)
    canaries = load_canaries(s)
    summary: dict = {"index_version": version, "queries": len(ev), "embedding_backend": s.embedding_backend,
                     "model_id": emb.model_id}
    with conn(s) as c:
        qvecs = {e["query_id"]: emb.embed([e["query_text"]])[0] for e in ev}
        # ---- quality: keyword vs vector vs hybrid (public tier, default mode)
        comp = {}
        for mode in ("keyword", "vector", "hybrid"):
            rows = []
            for e in ev:
                res = search(c, emb, s, e["query_text"], ["public"], version, top_k=20, mode=mode, qvec=qvecs[e["query_id"]])
                rows.append(M.per_query(M.rank_articles(res), set(e["relevant_article_ids_grade2"]), set(e["relevant_article_ids_grade1"])))
            comp[mode] = M.mean(rows)
        summary["comparison"] = comp
        summary["metrics"] = comp["hybrid"]
        # ---- stale hits: default mode (live behaviour) and unfiltered mode (informational)
        stale_default, stale_unf = [], []
        for e in ev:
            r1 = search(c, emb, s, e["query_text"], ["public"], version, top_k=5, qvec=qvecs[e["query_id"]])
            r2 = search(c, emb, s, e["query_text"], ["public"], version, top_k=5, include_deprecated=True,
                        qvec=qvecs[e["query_id"]])        # knowledge base only: what the current-only filter protects against
            stale_default.append(M.stale_hit_rate_at_5(r1))
            stale_unf.append(sum(1 for x in r2[:5] if not x["is_current"]) / 5.0)
        summary["stale_hit_rate_at_5"] = round(sum(stale_default) / len(ev), 4)
        summary["stale_hit_rate_at_5_unfiltered"] = round(sum(stale_unf) / len(ev), 4)
        # ---- privacy: canaries and PII over every chunk, and over every response
        leaks, pii = set(), 0
        for table in ("kb_chunk", "ticket_chunk"):
            for (txt,) in c.execute(f"SELECT text_masked FROM serving.{table} WHERE index_version=%s", (version,)):
                leaks.update(scan_canaries(txt, canaries))
                pii += len(verify_text(txt, with_iki=True))
        internal_leaks = 0
        for e in ev:
            for r in search(c, emb, s, e["query_text"], ["public"], version, top_k=20, qvec=qvecs[e["query_id"]]):
                leaks.update(scan_canaries(r["text"], canaries))
                if r["visibility_tier"] != "public" or r["document_id"].startswith("ticket:"):
                    internal_leaks += 1
        summary["canary_leaks"] = len(leaks)
        summary["canary_ids_leaked"] = sorted(leaks)
        summary["pii_findings"] = pii
        summary["internal_leaks_to_public"] = internal_leaks
        # ---- latency (in-process, concurrency 1, includes query embedding and database time)
        lat = []
        sample = (ev * ((s.latency_sample_size // max(len(ev), 1)) + 1))[: s.latency_sample_size]
        for e in sample:
            t0 = time.perf_counter()
            search(c, emb, s, e["query_text"], ["public"], version)
            lat.append((time.perf_counter() - t0) * 1000)
        summary["latency_ms"] = {"p50": round(M.percentile(lat, 0.5), 1), "p95": round(M.percentile(lat, 0.95), 1),
                                 "p99": round(M.percentile(lat, 0.99), 1), "samples": len(lat)}
        # ---- index lag: published source changes (silver) missing from the candidate
        lag = 0
        cand_docs = {r[0] for r in c.execute("SELECT DISTINCT document_id FROM serving.kb_chunk WHERE index_version=%s", (version,))}
        now = ctx.s.sim_date_of_day(ctx.day)
        for r in ctx.lake.query(f"SELECT article_id, version, published_on FROM {ctx.names.fq('silver', 'knowledge', 'article_version')}"):
            if r["published_on"] <= now and f"article:{r['article_id']}:{r['version']}" not in cand_docs:
                lag = max(lag, (now - r["published_on"]).days)
        summary["index_lag_days"] = lag
        summary["chunk_count"] = sum(c.execute(f"SELECT count(*) FROM serving.{t} WHERE index_version=%s", (version,)).fetchone()[0]
                                     for t in ("kb_chunk", "ticket_chunk"))
        c.execute("UPDATE serving.index_version SET eval_summary=%s WHERE version=%s", (json.dumps(summary), version))
        c.commit()
    return summary
