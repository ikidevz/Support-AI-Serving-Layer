"""09: silver quality gates S-01 to S-07."""
import _bootstrap  # noqa: F401
import sys

from src.quality.checks import record, silver_checks
from src.runtime import Blocked, run_script


def step(ctx):
    res = silver_checks(ctx)
    record(ctx, res)
    bad = [r for r in res if not r["passed"] and r["severity"] == "blocking"]
    if bad:
        raise Blocked(
            "; ".join(f"{r['id']}: {r['observed']} ({r['detail']})" for r in bad))
    return f"Silver checks: {sum(r['passed'] for r in res)} passed, {len(res) - sum(r['passed'] for r in res)} failed."


if __name__ == "__main__":
    sys.exit(run_script("09_check_silver", step))
