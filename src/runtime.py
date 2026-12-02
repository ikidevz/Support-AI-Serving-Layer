"""Script runtime: every stage script reads settings, records a run-ledger entry at start and end,
prints plain sentences, and exits 0 on success / non-zero on a blocking gate."""
from __future__ import annotations

import sys
import traceback
from datetime import datetime

from .ledger import batch_id, current_day
from .lake import Lake
from .log import say
from .settings import Names, Settings, load_settings


class Blocked(Exception):
    """A blocking gate failed (exit code 2)."""


class Ctx:
    def __init__(self, name: str):
        self.name = name
        self.s: Settings = load_settings()
        self.names = Names(self.s)
        self.day = current_day(self.s)
        self.run_id = f"{name}:{datetime.utcnow():%Y%m%dT%H%M%S%f}"
        self._lake: Lake | None = None
        self.message = ""

    @property
    def lake(self) -> Lake:
        if self._lake is None:
            self._lake = Lake(self.s)
            self._lake.ensure_platform()
        return self._lake

    @property
    def batch(self) -> str:
        return batch_id(self.day, 1)

    @property
    def sim_now(self) -> datetime:
        return self.s.day_end(self.day)

    def ledger(self, status: str, message: str = "") -> None:
        from .lake import lit
        L = self.lake
        tbl = self.names.fq("silver", "ops", "run_ledger")
        if status == "running":
            L.execute(f"INSERT INTO {tbl} VALUES ({lit(self.run_id)},{lit(self.name)},{self.day},'running',"
                      f"{lit(datetime.utcnow())},NULL,NULL)")
        else:
            L.execute(f"UPDATE {tbl} SET status={lit(status)}, finished_at={lit(datetime.utcnow())}, sim_day={self.day}, "
                      f"message={lit(message)} WHERE run_id={lit(self.run_id)}")

    def lineage(self, layer: str, output_table: str, inputs: list[str], rows: int) -> None:
        from .lake import lit
        tbl = self.names.fq(layer, "ops", "lineage")
        self.lake.execute(f"INSERT INTO {tbl} VALUES ({lit(self.run_id)},{lit(self.name)},{lit(output_table)},"
                          f"{lit(','.join(inputs))},{rows},{lit(self.sim_now)})")


def run_script(name: str, fn) -> int:
    """fn(ctx) -> one plain sentence. Wraps ledger start/end and exit codes."""
    ctx = Ctx(name)
    try:
        ctx.ledger("running")
    except Exception as e:                      # lake unavailable: still report clearly
        say(f"{name}: cannot reach the lake ({e})")
        return 1
    try:
        msg = fn(ctx)
        ctx.ledger("succeeded", msg or "")
        say(msg)
        return 0
    except Blocked as e:
        ctx.ledger("blocked", str(e))
        say(f"BLOCKED: {e}")
        return 2
    except Exception as e:
        ctx.ledger("failed", f"{type(e).__name__}: {e}")
        say(f"FAILED: {type(e).__name__}: {e}")
        traceback.print_exc(file=sys.stdout)
        return 1
