"""11: gold quality gates G-01 to G-04."""
import _bootstrap  # noqa: F401
import sys

from src.quality.checks import gold_checks, record
from src.runtime import Blocked, run_script


def step(ctx):
    res = gold_checks(ctx)
    record(ctx, res)
    bad = [r for r in res if not r["passed"] and r["severity"] == "blocking"]
    if bad:
        raise Blocked(
            "; ".join(f"{r['id']}: {r['observed']} ({r['detail']})" for r in bad))
    warn = [r["id"] for r in res if not r["passed"]]
    return f"Gold checks: {sum(r['passed'] for r in res)} passed, {len(warn)} warning(s) {warn if warn else ''}".strip()


if __name__ == "__main__":
    sys.exit(run_script("11_check_gold", step))
