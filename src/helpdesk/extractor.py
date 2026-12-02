"""Incremental watermark extraction (blueprint 9.3.1, script 05)."""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from ..ledger import batch_id
from ..pg import connect
from ..settings import Names, Settings, rng

TABLES = {"customer": "customer_id", "agent": "agent_id", "ticket": "ticket_id", "ticket_message": "message_id"}
WM = "watermarks.json"


def _wm_path(s: Settings) -> Path:
    return s.path("state", WM)


def read_watermarks(s: Settings) -> dict:
    p = _wm_path(s)
    return json.loads(p.read_text()) if p.exists() else {}


def _write_wm(s: Settings, wm: dict) -> None:
    p = _wm_path(s)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(wm, indent=2))
    tmp.replace(p)


def extract_helpdesk(s: Settings, day: int) -> dict:
    """Per table: rows with (updated_at, pk) after (watermark - overlap, 0), ordered by updated_at then pk.
    The watermark moves only after the parquet file is safely written. D-D09: when defects are on, 0.3% of the
    day's new ticket rows are withheld this cycle and delivered with the next one (messages can arrive before tickets)."""
    wm = read_watermarks(s)
    overlap = timedelta(minutes=s.extraction_overlap_minutes)
    extracted_at = s.day_end(day)
    bid = batch_id(day, 1)
    out_dir = s.path("extracts", "helpdesk")
    out_dir.mkdir(parents=True, exist_ok=True)
    deferred_path = s.path("state", "deferred_tickets.json")
    deferred = json.loads(deferred_path.read_text()) if deferred_path.exists() else []
    result = {"files": [], "rows": 0, "withheld": 0}
    new_deferred: list[int] = []
    with connect(Names(s).oltp_db, role="helpdesk") as c:
        # messages first, tickets after: this is what makes D-D09 possible
        for table in ("customer", "agent", "ticket_message", "ticket"):
            pk = TABLES[table]
            last = datetime.fromisoformat(wm[table]) if table in wm else datetime(1970, 1, 1)
            thr = last - overlap if table in wm else last
            cur = c.execute(f"SELECT * FROM helpdesk.{table} WHERE (updated_at, {pk}) > (%s, 0) ORDER BY updated_at, {pk}", (thr,))
            cols = [d.name for d in cur.description]
            rows = cur.fetchall()
            if table == "ticket":
                carried = []
                if deferred:
                    have = {r[0] for r in rows}
                    cur2 = c.execute("SELECT * FROM helpdesk.ticket WHERE ticket_id = ANY(%s) ORDER BY updated_at, ticket_id",
                                     ([d for d in deferred if d not in have],))
                    carried = cur2.fetchall()
                if s.defects_on and rows:
                    r = rng(s.seed, "d09", day)
                    newish = [x for x in rows if x[cols.index("created_at")] > extracted_at - timedelta(days=1)]
                    k = min(len(newish), max(1, int(0.003 * len(newish)))) if newish else 0
                    hold = {x[0] for x in r.sample(newish, k)} if k else set()
                    if hold:
                        rows = [x for x in rows if x[0] not in hold]
                        new_deferred = sorted(hold)
                        result["withheld"] = len(hold)
                rows = rows + carried
            if not rows:
                continue
            data = {col: [row[i] for row in rows] for i, col in enumerate(cols)}
            data["_extracted_at"] = [extracted_at] * len(rows)
            data["_extract_batch_id"] = [bid] * len(rows)
            path = out_dir / f"{table}_{extracted_at:%Y%m%d}_{bid}.parquet"
            tmp = path.with_suffix(".tmp")
            pq.write_table(pa.table(data), tmp)
            tmp.replace(path)
            written = pq.read_metadata(path).num_rows
            if written != len(rows):
                raise RuntimeError(f"extract of {table}: wrote {written} rows, selected {len(rows)}")
            new_max = max(row[cols.index("updated_at")] for row in rows)
            wm[table] = max(new_max, last).isoformat()       # moves only after the file exists
            _write_wm(s, wm)
            result["files"].append(str(path))
            result["rows"] += len(rows)
    deferred_path.parent.mkdir(parents=True, exist_ok=True)
    deferred_path.write_text(json.dumps(new_deferred))
    return result
