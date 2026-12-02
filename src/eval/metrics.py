"""Retrieval metrics (blueprint 9.3.9). Plain Python, fully transparent."""
from __future__ import annotations

import math


def rank_articles(results: list[dict]) -> list[int]:
    """Article ids in rank order, first occurrence only (several chunks may come from one article)."""
    seen, out = set(), []
    for r in results:
        a = r["article_id"]
        if a is not None and a not in seen:
            seen.add(a)
            out.append(a)
    return out


def per_query(ranked: list[int], g2: set[int], g1: set[int]) -> dict:
    rel = g2 | g1
    total = len(rel)
    out = {}
    out["hit@5"] = 1.0 if any(a in rel for a in ranked[:5]) else 0.0
    for k in (5, 10):
        out[f"recall@{k}"] = (sum(1 for a in ranked[:k] if a in rel) / min(k, total)) if total else 0.0
    mrr = 0.0
    for i, a in enumerate(ranked[:10], 1):
        if a in rel:
            mrr = 1.0 / i
            break
    out["mrr@10"] = mrr
    gain = lambda a: 3 if a in g2 else (1 if a in g1 else 0)  # noqa: E731
    dcg = sum(gain(a) / math.log2(i + 1) for i, a in enumerate(ranked[:10], 1))
    ideal = sorted([3] * len(g2) + [1] * len(g1), reverse=True)[:10]
    idcg = sum(g / math.log2(i + 1) for i, g in enumerate(ideal, 1))
    out["ndcg@10"] = dcg / idcg if idcg else 0.0
    return out


def mean(rows: list[dict]) -> dict:
    keys = rows[0].keys() if rows else []
    return {k: round(sum(r[k] for r in rows) / len(rows), 4) for k in keys}


def stale_hit_rate_at_5(results: list[dict]) -> float:
    top = results[:5]
    return sum(1 for r in top if not r["is_current"]) / 5.0


def percentile(vals: list[float], p: float) -> float:
    if not vals:
        return 0.0
    v = sorted(vals)
    k = (len(v) - 1) * p
    f, c = math.floor(k), math.ceil(k)
    return v[f] + (v[c] - v[f]) * (k - f)
