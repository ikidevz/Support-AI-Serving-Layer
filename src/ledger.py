"""Defect ledger (what was injected where; blueprint 7.4) and the simulated-day state file."""
from __future__ import annotations

import glob
import json
from pathlib import Path

import polars as pl

from .settings import Settings


class DefectLedger:
    def __init__(self):
        self.rows: list[dict] = []

    def add(self, defect_id: str, sim_day: int, entity: str, key, kind: str, expected: str, **detail):
        self.rows.append({"ledger_id": 0, "defect_id": defect_id, "sim_day": sim_day, "entity": entity,
                          "key": str(key), "kind": kind, "detail": json.dumps(detail, default=str),
                          "expected_outcome": expected})

    def write(self, s: Settings, name: str) -> Path:
        d = s.path("fixtures", "ledger")
        d.mkdir(parents=True, exist_ok=True)
        path = d / name
        for i, r in enumerate(self.rows, 1):
            r["ledger_id"] = i
        schema = {"ledger_id": pl.Int64, "defect_id": pl.Utf8, "sim_day": pl.Int64, "entity": pl.Utf8, "key": pl.Utf8,
                  "kind": pl.Utf8, "detail": pl.Utf8, "expected_outcome": pl.Utf8}
        pl.DataFrame(self.rows, schema=schema).write_parquet(path)
        return path


def read_ledger(s: Settings) -> pl.DataFrame:
    files = sorted(glob.glob(str(s.path("fixtures", "ledger", "defect_ledger*.parquet"))))
    return pl.concat([pl.read_parquet(f) for f in files]) if files else pl.DataFrame()


# ---------------------------------------------------------------- sim state
def read_state(s: Settings) -> dict:
    if s.state_file.exists():
        return json.loads(s.state_file.read_text())
    return {"last_day": 0}


def write_state(s: Settings, state: dict) -> None:
    s.state_file.parent.mkdir(parents=True, exist_ok=True)
    tmp = s.state_file.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2))
    tmp.replace(s.state_file)


def current_day(s: Settings) -> int:
    """Simulated day being processed: last_day from state, or the day of an explicit run_date (replay)."""
    if s.run_date != "auto":
        from datetime import date
        return (date.fromisoformat(s.run_date) - s.start_date).days
    return read_state(s)["last_day"]


def batch_id(day: int, seq: int = 1) -> str:
    return f"B{day:03d}-{seq:02d}"
