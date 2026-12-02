"""16: serving contract tests (P-07) against the active index."""
import _bootstrap  # noqa: F401
import sys

from src.api.contract import run_checks
from src.runtime import Blocked, run_script


def step(ctx):
    res = run_checks(ctx.s)
    bad = [f"{n} ({d})" if d else n for n, ok, d in res if not ok]
    if bad:
        raise Blocked("contract failed: " + "; ".join(bad))
    return f"Serving contract: {len(res)} checks passed."


if __name__ == "__main__":
    sys.exit(run_script("16_test_serving_contract", step))
