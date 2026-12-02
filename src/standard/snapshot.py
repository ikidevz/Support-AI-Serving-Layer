"""A read-only picture of the platform that the lint rules judge (so rules can be tested against broken copies)."""
from __future__ import annotations

from dataclasses import dataclass

import yaml

from ..pg import connect
from ..settings import ROOT
from .registry import Entry, load_registry, load_standard


@dataclass
class Snapshot:
    settings_env: str
    catalogs: list[str]
    objects: list[tuple[str, str, str, str]]            # (layer, catalog, schema, table)
    registry: list[Entry]
    standard: dict
    masking_columns: set[str]
    lineage: list[tuple[str, list[str]]]                # (output_table, inputs) latest per output
    dq_passed: set[str]
    bronze_overdue_rows: int
    retired_versions: int
    kept_versions: int


def snapshot_live(ctx) -> Snapshot:
    from ..pipeline.bronze import expired_eligible
    s, n, lake = ctx.s, ctx.names, ctx.lake
    objs = []
    for cat, sch, tbl in lake.list_tables():
        layer = cat.rsplit("_", 1)[0]
        objs.append((layer, cat, sch, tbl))
    retired = 0
    try:
        with connect(n.platinum_db, role="serving") as c:
            for (tbl,) in c.execute("SELECT table_name FROM information_schema.tables WHERE table_schema='serving'"):
                objs.append(("platinum", n.platinum_db, "serving", tbl))
            retired = c.execute("SELECT count(*) FROM serving.index_version WHERE status='retired'").fetchone()[0]
            plat_lin = c.execute("SELECT output_table, inputs, recorded_at FROM serving.lineage").fetchall()
    except Exception:
        plat_lin = []
    lin: dict[str, tuple] = {}
    for layer in ("bronze", "silver", "gold"):
        for r in lake.query(f"SELECT output_table, inputs, recorded_at FROM {n.fq(layer, 'ops', 'lineage')}"):
            k = r["output_table"]
            if k not in lin or r["recorded_at"] >= lin[k][1]:
                lin[k] = (r["inputs"].split(",") if r["inputs"] else [], r["recorded_at"])
    for out, inputs, at in plat_lin:
        if out not in lin or at >= lin[out][1]:
            lin[out] = (inputs.split(",") if inputs else [], at)
    dq: dict[str, tuple] = {}
    for r in lake.query(f"SELECT check_id, passed, checked_at FROM {n.fq('silver', 'ops', 'dq_results')}"):
        if r["check_id"] not in dq or r["checked_at"] >= dq[r["check_id"]][1]:
            dq[r["check_id"]] = (r["passed"], r["checked_at"])
    mask = set(yaml.safe_load((ROOT / "config" / "masking_profile.yaml").read_text())["columns"])
    std = load_standard()
    return Snapshot(s.environment, n.lake_catalogs() + [n.platinum_db], objs, load_registry(), std, mask,
                    [(k, v[0]) for k, v in lin.items()], {k for k, v in dq.items() if v[0]}, expired_eligible(ctx), retired,
                    std["retention"]["index_versions_kept"])
