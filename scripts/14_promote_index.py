"""14: apply the promotion gate; on success flip the active version atomically (blue/green)."""
import _bootstrap  # noqa: F401
import sys

from src.eval.gate import check, load_thresholds
from src.platinum.index import conn, promote
from src.runtime import Blocked, run_script


def step(ctx):
    with conn(ctx.s) as c:
        r = c.execute(
            "SELECT version, eval_summary FROM serving.index_version WHERE status='candidate' ORDER BY version DESC LIMIT 1").fetchone()
    if not r:
        raise Blocked("no candidate index to promote")
    version, summ = r
    if not summ:
        raise Blocked(
            f"index {version} has not been evaluated; run 13_evaluate_index.py first")
    ok, reasons = check(summ, load_thresholds())
    if not ok:
        raise Blocked(f"held back: {'; '.join(reasons)}")
    res = promote(ctx.s, version)
    return f"Index {res['promoted']} promoted" + (f"; index {res['retired']} retired." if res["retired"] else ".")


if __name__ == "__main__":
    sys.exit(run_script("14_promote_index", step))
