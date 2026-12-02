"""02: create the helpdesk OLTP database and load customers, agents and the first 60% of tickets and messages."""
import _bootstrap  # noqa: F401
import sys

from src.helpdesk.oltp import initial_load
from src.ledger import DefectLedger, write_state
from src.runtime import Blocked, run_script
import polars as pl


def step(ctx):
    s = ctx.s
    ledger = DefectLedger()
    r = initial_load(s, ledger)
    ledger.write(s, "defect_ledger.parquet")
    write_state(s, {"last_day": 0})
    for p in (s.path("state", "watermarks.json"), s.path("state", "deferred_tickets.json")):
        p.unlink(missing_ok=True)
    truth_n = pl.read_parquet(s.path("fixtures", "truth", "tickets.parquet")).filter(
        pl.col("sim_day") == 0).height
    if r["new_tickets"] != truth_n:
        raise Blocked(
            f"row counts differ from truth: loaded {r['new_tickets']}, truth has {truth_n}")
    return (f"Helpdesk database ready: {r['customers']:,} customers, {r['new_tickets']:,} tickets, "
            f"{r['new_messages']:,} messages.")


if __name__ == "__main__":
    sys.exit(run_script("02_load_helpdesk_database", step))
