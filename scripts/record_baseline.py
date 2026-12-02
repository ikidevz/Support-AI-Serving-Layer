"""Record the measured baseline into config/eval_thresholds.toml (and an ADR stub). Run once after a first evaluation.
Thresholds = measured value with a safety margin; privacy and isolation limits stay at 0."""
import _bootstrap  # noqa: F401
import json
import sys
from datetime import date

from src.platinum.index import conn
from src.runtime import Blocked, run_script
from src.eval.gate import thresholds_path
from src.settings import ROOT

MARGIN = 0.03


def step(ctx):
    with conn(ctx.s) as c:
        r = c.execute(
            "SELECT version, eval_summary FROM serving.index_version WHERE eval_summary IS NOT NULL ORDER BY version DESC LIMIT 1").fetchone()
    if not r:
        raise Blocked("no evaluated index; run 13_evaluate_index.py first")
    v, s = r
    m, lat = s["metrics"], s["latency_ms"]
    def floor(x): return max(0.0, round(x - MARGIN, 2))  # noqa: E731
    vals = {"hit_at_5_min": floor(m["hit@5"]), "recall_at_5_min": floor(m["recall@5"]), "recall_at_10_min": floor(m["recall@10"]),
            "mrr_at_10_min": floor(m["mrr@10"]), "ndcg_at_10_min": floor(m["ndcg@10"]),
            "p95_latency_ms_max": round(max(lat["p95"] * 2, 50), 0)}
    text = ("canary_leaks_max = 0\npii_findings_max = 0\ninternal_leaks_to_public_max = 0\nstale_hit_rate_at_5_max = 0.0\n"
            "index_lag_days_max = 0\n\n" + "\n".join(f"{k} = {x}" for k, x in vals.items()) + "\n")
    thresholds_path().write_text(
        f"# Baseline recorded {date.today()} from index {v} ({s['embedding_backend']} embeddings, model {s['model_id']}).\n"
        f"# Margin {MARGIN}. Re-record with scripts/record_baseline.py after changing the model or chunking.\n" + text)
    adr = (thresholds_path().parent if thresholds_path().parent != ROOT /
           "config" else ROOT / "docs" / "adr") / "0007-eval-thresholds.md"
    adr.write_text(f"# ADR 0007: Evaluation thresholds\n\nStatus: accepted ({date.today()})\n\n"
                   f"Thresholds were set from the measured baseline of index {v} using the `{s['embedding_backend']}` embedding backend "
                   f"(model `{s['model_id']}`), minus a margin of {MARGIN}. Privacy and isolation limits are 0.\n\n"
                   f"```json\n{json.dumps({'measured': m, 'latency_ms': lat, 'comparison': s['comparison']}, indent=2)}\n```\n\n"
                   "If the embedding backend is `hashing`, these numbers only gate the stand-in. Re-record with a real model (spike S1).\n")
    return f"Baseline recorded from index {v}: hit@5 >= {vals['hit_at_5_min']}, MRR@10 >= {vals['mrr_at_10_min']}, p95 <= {vals['p95_latency_ms_max']} ms."


if __name__ == "__main__":
    sys.exit(run_script("record_baseline", step))
