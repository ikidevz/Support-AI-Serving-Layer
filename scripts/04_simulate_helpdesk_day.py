"""04: advance the simulation by one day: new tickets and messages, duplicates, erasure requests, bulk update,
late commits, and the day's knowledge-base delta (new article versions)."""
import _bootstrap  # noqa: F401
import sys

from src.generate.knowledge import render_delta
from src.helpdesk.oltp import simulate_day
from src.ledger import DefectLedger, read_state, write_state
from src.runtime import Blocked, run_script


def step(ctx):
    s = ctx.s
    state = read_state(s)
    day = state["last_day"] + 1
    if day > s.days_to_simulate:
        raise Blocked(
            f"already simulated {s.days_to_simulate} day(s); raise days_to_simulate to continue")
    ledger = DefectLedger()
    r = simulate_day(s, day, ledger)
    k = render_delta(s, day, ledger)
    ledger.write(s, f"defect_ledger_day{day:03d}.parquet")
    write_state(s, {"last_day": day})
    ctx.day = day
    return (f"Day {day} ({s.sim_date_of_day(day)}): {r['new_tickets'] + r['duplicates']} tickets, {r['new_messages'] + r['duplicates']} messages, "
            f"{r['erasures']} erasure request(s), {k['edited_articles']} article edit(s).")


if __name__ == "__main__":
    sys.exit(run_script("04_simulate_helpdesk_day", step))
