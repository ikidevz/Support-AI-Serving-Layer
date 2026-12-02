"""Index lifecycle: build candidate, P-checks, promote (blue/green), rollback (blueprint 9.3.5 step 5, 9.3.7)."""
from __future__ import annotations

import hashlib
import tomllib
from datetime import datetime

import numpy as np

from ..generate.topic_bank import load_bank
from ..masking import verify_text
from ..pg import connect, ensure_database
from ..runtime import Blocked
from ..settings import ROOT, Names, Settings
from ..standard.registry import load_registry
from .chunker import chunk_document, chunk_id, content_hash
from .embed import get_embedder
from .search import parse_vec, vec_literal

MASKER_PROFILE_VERSION = "1"


def conn(s: Settings, autocommit: bool = False):
    return connect(Names(s).platinum_db, role="serving", autocommit=autocommit)


def init_serving(s: Settings) -> None:
    ensure_database(Names(s).platinum_db, vector=True)
    with conn(s) as c:
        c.execute((ROOT / "sql" / "platinum" / "serving.sql").read_text())
        reg = tomllib.loads((ROOT / "config" / "consumers.toml").read_text())["consumer"]
        for x in reg:
            c.execute("INSERT INTO serving.consumer_registry VALUES (%s,%s,%s,%s,%s) ON CONFLICT (consumer_id) DO UPDATE SET "
                      "tiers=EXCLUDED.tiers, rate_limit_per_minute=EXCLUDED.rate_limit_per_minute, "
                      "api_key_hash=EXCLUDED.api_key_hash, owner=EXCLUDED.owner",
                      (x["consumer_id"], x["tiers"], x["rate_limit_per_minute"],
                       hashlib.sha256(x["api_key"].encode()).hexdigest(), x["owner"]))
        c.commit()


def active_version(c) -> int | None:
    r = c.execute("SELECT version FROM serving.index_version WHERE status='active'").fetchone()
    return r[0] if r else None


def erasure_sweep(s: Settings, erased_ticket_ids: list[int]) -> int:
    """Delete every chunk derived from erased tickets from EVERY retained index version (rollback cannot restore them)."""
    if not erased_ticket_ids:
        return 0
    with conn(s) as c:
        n = c.execute("DELETE FROM serving.ticket_chunk WHERE ticket_id = ANY(%s)", (erased_ticket_ids,)).rowcount
        if n:
            c.execute("INSERT INTO serving.purge_log VALUES (%s, NULL, 'ticket_chunk', %s, %s)",
                      (datetime.utcnow(), len(erased_ticket_ids), n))
        c.commit()
    return n


def build_candidate(ctx) -> dict:
    s, names = ctx.s, ctx.names
    emb = get_embedder(s)
    init_serving(s)
    doc_tbl = names.fq("gold", "knowledge_health", "ai_ready_document")
    entry = next(e for e in load_registry() if e.layer == "gold" and e.table == "ai_ready_document")
    if entry.certification != "certified":                     # P-06 at the source: certified gold only
        raise Blocked("ai_ready_document is not certified in the registry; platinum reads certified gold only")
    erased = [int(r["ticket_id"]) for r in ctx.lake.query(f"SELECT ticket_id FROM {names.fq('silver', 'support', 'ticket')} WHERE is_erased")]
    swept = erasure_sweep(s, erased)
    docs = ctx.lake.query(f"SELECT * FROM {doc_tbl} WHERE quality_ok ORDER BY document_id")
    tags = {t.id: t.tags for t in load_bank()}
    mid, rev = emb.model_id, emb.revision
    now = datetime.utcnow()
    with conn(s) as c:
        for t in ("kb_chunk", "ticket_chunk"):
            c.execute(f"DELETE FROM serving.{t} WHERE index_version IN (SELECT version FROM serving.index_version WHERE status IN ('building','candidate'))")
        c.execute("DELETE FROM serving.index_version WHERE status IN ('building','candidate')")
        version = (c.execute("SELECT coalesce(max(version),0) FROM serving.index_version").fetchone()[0]) + 1
        c.execute("INSERT INTO serving.index_version (version,status,model_id,model_revision,chunker_version,masker_profile_version,created_at) "
                  "VALUES (%s,'building',%s,%s,%s,%s,%s)", (version, mid, rev, s.chunker_version, MASKER_PROFILE_VERSION, now))
        act = active_version(c)
        reuse: dict[str, tuple[str, np.ndarray]] = {}
        if act is not None:
            for t in ("kb_chunk", "ticket_chunk"):
                for cid, ch, et in c.execute(f"SELECT chunk_id, content_hash, embedding::text FROM serving.{t} WHERE index_version=%s", (act,)):
                    reuse[cid] = (ch, parse_vec(et))
        # ---- chunk
        planned, per_doc_count = [], {}
        for d in docs:
            chunks = chunk_document(d, emb, s)
            per_doc_count[d["document_id"]] = len(chunks)
            for ch in chunks:
                h = content_hash(ch.text, s, mid, rev)
                planned.append((d, ch, h, chunk_id(d["document_id"], ch.chunk_no, h)))
        # ---- embed only what changed
        todo = [i for i, (_, ch, h, cid) in enumerate(planned) if not (cid in reuse and reuse[cid][0] == h)]
        vecs: dict[int, np.ndarray] = {}
        for b in range(0, len(todo), s.embedding_batch_size):
            idx = todo[b:b + s.embedding_batch_size]
            arr = emb.embed([planned[i][1].text for i in idx])
            for i, v in zip(idx, arr):
                vecs[i] = v
        reused = len(planned) - len(todo)
        # ---- verify (P-03) and insert
        bad_vec = 0
        rows_kb, rows_tk = [], []
        for i, (d, ch, h, cid) in enumerate(planned):
            v = vecs[i] if i in vecs else reuse[cid][1]
            if v.shape[0] != s.embedding_dim or not np.all(np.isfinite(v)) or abs(float(np.linalg.norm(v)) - 1) > 0.001:
                bad_vec += 1
            flags = ["injection_suspected"] if d["injection_flag"] else []
            common = (cid, d["document_id"])
            if d["document_type"] == "article_version":
                rows_kb.append(common + (int(d["source_id"]), d["version"], ch.chunk_no, d["product"], tags.get(d["topic_id"], []),
                                         ch.text, ch.token_count, vec_literal(v), ch.text, h, d["visibility_tier"],
                                         bool(d["is_current"]), version, flags, now))
            else:
                rows_tk.append(common + (int(d["source_id"]), d["topic_id"], ch.chunk_no, d["product"], tags.get(d["topic_id"], []),
                                         ch.text, ch.token_count, vec_literal(v), ch.text, h, d["visibility_tier"],
                                         bool(d["is_current"]), version, flags, now))
        cfg = s.fts_config
        cur = c.cursor()
        cur.executemany(
            f"INSERT INTO serving.kb_chunk (chunk_id,document_id,article_id,article_version,chunk_no,product,tags,text_masked,token_count,"
            f"embedding,fts_vector,content_hash,visibility_tier,is_current,index_version,flags,created_at) VALUES "
            f"(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::vector,to_tsvector('{cfg}'::regconfig,%s),%s,%s,%s,%s,%s,%s)", rows_kb)
        cur.executemany(
            f"INSERT INTO serving.ticket_chunk (chunk_id,document_id,ticket_id,topic_id,chunk_no,product,tags,text_masked,token_count,"
            f"embedding,fts_vector,content_hash,visibility_tier,is_current,index_version,flags,created_at) VALUES "
            f"(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::vector,to_tsvector('{cfg}'::regconfig,%s),%s,%s,%s,%s,%s,%s)", rows_tk)
        if s.vector_index in ("hnsw", "ivfflat"):
            for t in ("kb_chunk", "ticket_chunk"):
                c.execute(f"CREATE INDEX IF NOT EXISTS {t}_vec ON serving.{t} USING {s.vector_index} (embedding vector_cosine_ops)")
        # ---- P-checks
        checks = []
        out_of_bounds = sum(1 for (d, ch, h, cid) in planned
                            if ch.token_count > s.max_chunk_tokens or (ch.token_count < s.min_chunk_tokens and per_doc_count[d["document_id"]] > 1))
        checks.append(("P-01", out_of_bounds == 0, out_of_bounds, "chunks outside min/max tokens"))
        findings = sum(len(verify_text(ch.text, with_iki=True)) for (_, ch, _, _) in planned)
        checks.append(("P-02", findings == 0, findings, "verify findings in chunk text"))
        checks.append(("P-03", bad_vec == 0, bad_vec, "bad embeddings (dimension, finiteness, norm)"))
        n_db = sum(c.execute(f"SELECT count(*) FROM serving.{t} WHERE index_version=%s", (version,)).fetchone()[0] for t in ("kb_chunk", "ticket_chunk"))
        checks.append(("P-04", n_db == len(planned), f"{n_db} vs {len(planned)}", "chunk count equals expected from ai_ready_document"))
        row = c.execute("SELECT model_id, model_revision, chunker_version FROM serving.index_version WHERE version=%s", (version,)).fetchone()
        checks.append(("P-05", row == (mid, rev, s.chunker_version), str(row), "one model/revision/chunker per index version"))
        inputs = [doc_tbl]
        ok6 = all(any(e.layer == "gold" and e.certification == "certified" and names.fq("gold", e.schema, e.table) == i for e in load_registry()) for i in inputs)
        checks.append(("P-06", ok6, inputs, "lineage inputs are certified gold only"))
        failed = [x for x in checks if not x[1]]
        if failed:
            c.rollback()
            raise Blocked("; ".join(f"{k}: {obs} ({d})" for k, _, obs, d in failed))
        c.execute("UPDATE serving.index_version SET status='candidate', doc_count=%s, chunk_count=%s WHERE version=%s",
                  (len(docs), len(planned), version))
        for tbl, nrows in (("kb_chunk", len(rows_kb)), ("ticket_chunk", len(rows_tk))):
            c.execute("INSERT INTO serving.lineage VALUES (%s,%s,%s,%s,%s,%s)",
                      (ctx.run_id, ctx.name, f"{names.platinum_db}.serving.{tbl}", ",".join(inputs), nrows, ctx.sim_now))
        # retire beyond kept (oldest first), deleting their chunks
        trim_retired(c, s)
        c.commit()
    return {"version": version, "chunks": len(planned), "docs": len(docs), "embedded": len(todo), "reused": reused,
            "erased_chunks_removed": swept, "checks": checks}


def trim_retired(c, s: Settings) -> None:
    """Keep at most `index_versions_kept` retired versions (for rollback); delete the oldest with their chunks."""
    retired = [r[0] for r in c.execute("SELECT version FROM serving.index_version WHERE status='retired' ORDER BY version")]
    for v in retired[: max(0, len(retired) - s.index_versions_kept)]:
        for t in ("kb_chunk", "ticket_chunk"):
            c.execute(f"DELETE FROM serving.{t} WHERE index_version=%s", (v,))
        c.execute("DELETE FROM serving.index_version WHERE version=%s", (v,))


def promote(s: Settings, version: int) -> dict:
    """Blue/green: in one transaction retire the active version and activate the candidate."""
    with conn(s) as c:
        st = c.execute("SELECT status FROM serving.index_version WHERE version=%s", (version,)).fetchone()
        if not st or st[0] != "candidate":
            raise Blocked(f"index {version} is not a candidate")
        now = datetime.utcnow()
        old = active_version(c)
        c.execute("UPDATE serving.index_version SET status='retired', retired_at=%s WHERE status='active'", (now,))
        c.execute("UPDATE serving.index_version SET status='active', promoted_at=%s WHERE version=%s", (now, version))
        trim_retired(c, s)
        c.commit()
    return {"promoted": version, "retired": old}


def rollback(s: Settings) -> dict:
    with conn(s) as c:
        prev = c.execute("SELECT version FROM serving.index_version WHERE status='retired' ORDER BY retired_at DESC, version DESC LIMIT 1").fetchone()
        if not prev:
            raise Blocked("no retired index version to roll back to")
        now = datetime.utcnow()
        cur = active_version(c)
        c.execute("UPDATE serving.index_version SET status='retired', retired_at=%s WHERE status='active'", (now,))
        c.execute("UPDATE serving.index_version SET status='active', promoted_at=%s, retired_at=NULL WHERE version=%s", (now, prev[0]))
        c.commit()
    return {"active": prev[0], "was": cur}
