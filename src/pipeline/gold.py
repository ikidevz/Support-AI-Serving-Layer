"""Gold: certified marts and ai_ready_document (script 10)."""
from __future__ import annotations

import re

from ..lake import lineage_inputs
from ..settings import ROOT


def build_gold(ctx) -> dict:
    lake = ctx.lake
    text = lake._fmt((ROOT / "sql" / "lake" / "gold.sql").read_text())
    stmts = [x.strip() for x in re.split(r";\s*(?:\n|$)", text) if x.strip()]
    out = {}
    for st in stmts:
        lake.execute(st)
        m = re.match(r"CREATE TABLE (\S+) AS", st, re.I)
        if m:
            tbl = m.group(1)
            n = lake.count(tbl)
            ctx.lineage("gold", tbl, lineage_inputs(st), n)
            out[tbl.split(".")[-1]] = n
    return out
