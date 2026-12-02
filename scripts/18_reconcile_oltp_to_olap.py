"""18: reconcile the OLTP source with bronze, silver, gold and platinum by count and by content; explain every difference."""
import _bootstrap  # noqa: F401
import sys

from src.log import say
from src.reconcile import reconcile, waterfall
from src.runtime import Blocked, run_script


def step(ctx):
    res = reconcile(ctx)
    say(waterfall(ctx))
    for c in res:
        say(f"  [{'ok ' if c.ok else 'FAIL'}] {c.name}" +
            ("" if c.ok else f"  expected={str(c.expected)[:80]} observed={str(c.observed)[:80]} {c.note}"))
    bad = [c for c in res if not c.ok]
    if bad:
        raise Blocked(
            f"{len(bad)} reconciliation check(s) failed: " + "; ".join(c.name for c in bad))
    return f"OLTP to OLAP reconciliation: {len(res)} checks passed."


if __name__ == "__main__":
    sys.exit(run_script("18_reconcile_oltp_to_olap", step))
