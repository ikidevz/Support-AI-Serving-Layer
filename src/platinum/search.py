"""Hybrid retrieval (blueprint 9.3.8): filters -> vector + full-text candidates -> reciprocal rank fusion."""
from __future__ import annotations

import re

import numpy as np

from ..settings import Settings

COLS = ("chunk_id, document_id, product, text_masked, token_count, is_current, flags, visibility_tier, chunk_no")


def vec_literal(v) -> str:
    return "[" + ",".join(f"{x:.7f}" for x in v) + "]"


def parse_vec(txt: str) -> np.ndarray:
    return np.array([float(x) for x in txt.strip("[]").split(",")], dtype=np.float32)


def or_tsquery(q: str, limit: int = 40) -> str:
    toks, seen = [], set()
    for t in re.findall(r"[A-Za-z0-9]+", q.lower()):
        if len(t) >= 2 and t not in seen:
            seen.add(t)
            toks.append(t)
    return " | ".join(toks[:limit])


def _tables(tiers: list[str]) -> list[tuple[str, str]]:
    t = [("kb_chunk", "article_id, article_version")]
    if "internal" in tiers:
        t.append(("ticket_chunk", "ticket_id, topic_id"))
    return t


def _filters(tiers, include_deprecated, product):
    where = ("index_version = %(v)s AND visibility_tier = ANY(%(tiers)s) AND (is_current OR %(incl)s) "
             "AND (%(prod)s::text IS NULL OR product = %(prod)s) "
             "AND (%(internal)s OR NOT ('injection_suspected' = ANY(flags)))")
    params = {"tiers": tiers, "incl": bool(include_deprecated), "internal": "internal" in tiers}
    return where, params


def search(conn, emb, s: Settings, q: str, tiers: list[str], version: int, product: str | None = None,
           top_k: int | None = None, include_deprecated: bool = False, mode: str = "hybrid",
           qvec=None) -> list[dict]:
    top_k = min(top_k or s.top_k_default, s.top_k_max)
    where, params = _filters(tiers, include_deprecated, product)
    params.update(v=version, prod=product)
    vec_list, txt_list = [], []
    if mode in ("hybrid", "vector"):
        qv = vec_literal(qvec if qvec is not None else emb.embed([q])[0])
        for table, extra in _tables(tiers):
            rows = conn.execute(
                f"SELECT {COLS}, {extra}, embedding <=> %(qv)s::vector AS dist FROM serving.{table} WHERE {where} "
                f"ORDER BY dist, chunk_id LIMIT %(n)s", {**params, "qv": qv, "n": s.vector_candidates}).fetchall()
            vec_list += [(r, table) for r in rows]
        vec_list.sort(key=lambda x: (x[0][-1], x[0][0]))
        vec_list = vec_list[: s.vector_candidates]
    if mode in ("hybrid", "keyword"):
        tsq = or_tsquery(q)
        if tsq:
            for table, extra in _tables(tiers):
                rows = conn.execute(
                    f"SELECT {COLS}, {extra}, ts_rank_cd(fts_vector, qq) AS rk FROM serving.{table}, "
                    f"to_tsquery(%(cfg)s::regconfig, %(tsq)s) qq WHERE {where} AND fts_vector @@ qq "
                    f"ORDER BY rk DESC, chunk_id LIMIT %(n)s", {**params, "cfg": s.fts_config, "tsq": tsq, "n": s.text_candidates}).fetchall()
                txt_list += [(r, table) for r in rows]
            txt_list.sort(key=lambda x: (-x[0][-1], x[0][0]))
            txt_list = txt_list[: s.text_candidates]
    scores: dict[str, float] = {}
    rec: dict[str, tuple] = {}
    for lst in (vec_list, txt_list):
        for rank, (row, table) in enumerate(lst, 1):
            scores[row[0]] = scores.get(row[0], 0.0) + 1.0 / (s.rrf_k + rank)
            rec[row[0]] = (row, table)
    ordered = sorted(scores, key=lambda cid: (-scores[cid], cid))
    out, per_doc = [], {}
    for cid in ordered:
        row, table = rec[cid]
        doc = row[1]
        if per_doc.get(doc, 0) >= s.max_per_document:
            continue
        per_doc[doc] = per_doc.get(doc, 0) + 1
        is_kb = table == "kb_chunk"
        article_id = row[9] if is_kb else None
        article_version = row[10] if is_kb else None
        title = (row[3].split("\n", 1)[0]).split(" - ")[0]
        out.append({"rank": len(out) + 1, "chunk_id": cid, "document_id": doc, "article_id": article_id,
                    "article_version": article_version, "score": round(scores[cid], 6), "text": row[3],
                    "citation": {"title": title, "article_id": article_id, "version": article_version},
                    "product": row[2], "is_current": row[5], "flags": list(row[6]), "visibility_tier": row[7],
                    "token_count": row[4]})
        if len(out) >= top_k:
            break
    return out
