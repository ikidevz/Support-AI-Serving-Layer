"""13: evaluate the candidate index (read-only): quality, keyword/vector/hybrid comparison, canaries, PII,
tier isolation, latency; writes eval_summary into serving.index_version."""
import _bootstrap  # noqa: F401
import json
import sys

from src.eval.gate import check, load_thresholds
from src.eval.harness import evaluate
from src.platinum.index import conn
from src.runtime import Blocked, run_script


def step(ctx):
    s = ctx.s
    with conn(s) as c:
        r = c.execute(
            "SELECT version FROM serving.index_version WHERE status='candidate' ORDER BY version DESC LIMIT 1").fetchone()
    if not r:
        raise Blocked(
            "no candidate index to evaluate; run 12_build_platinum_index.py first")
    summ = evaluate(ctx, r[0])
    d = s.path("reports")
    d.mkdir(parents=True, exist_ok=True)
    (d / f"eval_index_{r[0]}.json").write_text(json.dumps(summ, indent=2))
    m, lat = summ["metrics"], summ["latency_ms"]
    msg = (f"Evaluation: hit@5 {m['hit@5']:.2f}, MRR@10 {m['mrr@10']:.2f}, canary leaks {summ['canary_leaks']}, "
           f"internal leaks {summ['internal_leaks_to_public']}, p95 {lat['p95']:.0f} ms.")
    ok, reasons = check(summ, load_thresholds())
    if not ok and not reasons[0].startswith("baseline not set"):
        raise Blocked(msg + " Below threshold: " + "; ".join(reasons))
    return msg + (" (baseline not set)" if reasons and reasons[0].startswith("baseline not set") else "")


if __name__ == "__main__":
    sys.exit(run_script("13_evaluate_index", step))
