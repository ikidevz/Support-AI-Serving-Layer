"""17: lint the platform against the medallion standard (M1-M10), prove each rule catches a seeded violation,
load the registry into ops, stamp ownership comments, regenerate docs/data-catalog.md."""
import _bootstrap  # noqa: F401
import sys

from src.lake import lit
from src.runtime import Blocked, run_script
from src.settings import ROOT
from src.standard.catalog import render_catalog, stamp_and_load
from src.standard.rules import RULES, broken_copies, lint
from src.standard.snapshot import snapshot_live


def step(ctx):
    snap = snapshot_live(ctx)
    res = lint(snap)
    tbl = ctx.names.fq("silver", "ops", "standard_lint_results")
    for rule, v in res.items():
        ctx.lake.execute(
            f"INSERT INTO {tbl} VALUES ({lit(ctx.run_id)},{lit(rule)},{lit(not v)},{lit('; '.join(v))},{lit(ctx.sim_now)})")
    # fixtures: every rule must report its own seeded violation
    blind = [r for r, c in broken_copies(snap).items() if not RULES[r](c)]
    stamped = stamp_and_load(ctx)
    (ROOT / "docs" / "data-catalog.md").write_text(render_catalog(ctx.s.environment))
    if blind:
        raise Blocked(
            f"lint rules blind to their own seeded violation: {blind}")
    bad = {r: v for r, v in res.items() if v}
    if bad:
        raise Blocked("; ".join(
            f"{r}: {v[0]}" + (f" (+{len(v) - 1} more)" if len(v) > 1 else "") for r, v in bad.items()))
    return f"Standard check: 10 of 10 rules pass, 10 of 10 catch their seeded violation; {stamped} tables stamped; catalog regenerated."


if __name__ == "__main__":
    sys.exit(run_script("17_check_standard", step))
