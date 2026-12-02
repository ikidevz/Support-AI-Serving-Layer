"""Generated data catalog page, registry load into ops tables, and ownership comments (blueprint 6.7)."""
from __future__ import annotations

from ..pg import connect
from .registry import load_registry


def comment_text(e) -> str:
    return f"owner={e.owner_role}; steward={e.steward}; grain={e.grain}; certification={e.certification}"


def stamp_and_load(ctx) -> int:
    """Load the registry into every lake catalog's ops.table_registry and stamp COMMENTs on live tables."""
    n, lake = ctx.names, ctx.lake
    reg = load_registry()
    live = {(c.rsplit("_", 1)[0], s, t) for c, s, t in lake.list_tables()}
    tbl = n.fq("silver", "ops", "table_registry")
    lake.execute(f"DELETE FROM {tbl}")
    rows = [[e.layer, e.schema, e.table, e.kind, e.owner_role, e.steward, e.grain, e.description, e.contains_pii, e.certification,
             e.freshness_sla_hours, ",".join(e.consumers), e.retention_days, e.contract_version] for e in reg]
    lake.insert(tbl, ["layer", "schema_name", "table_name", "kind", "owner_role", "steward", "grain", "description", "contains_pii",
                      "certification", "freshness_sla_hours", "consumers", "retention_days", "contract_version"], rows)
    stamped = 0
    for e in reg:
        if e.layer in ("bronze", "silver", "gold") and (e.layer, e.schema, e.table) in live:
            lake.comment_table(n.fq(e.layer, e.schema, e.table), comment_text(e))
            stamped += 1
    try:
        with connect(n.platinum_db, role="serving") as c:
            for e in reg:
                if e.layer == "platinum":
                    c.execute(f"COMMENT ON TABLE serving.{e.table} IS %s", (comment_text(e),))
                    stamped += 1
            c.commit()
    except Exception:
        pass
    return stamped


def render_catalog(env: str) -> str:
    reg = load_registry()
    out = ["# Data catalog", "", f"Generated from `config/registry/table_registry.toml` (environment `{env}`). Do not edit by hand.", ""]
    for layer in ("bronze", "silver", "gold", "platinum"):
        out += [f"## {layer.capitalize()}", "", "| Table | Kind | Owner | Steward | Grain | Consumers | Certification |", "|---|---|---|---|---|---|---|"]
        for e in [x for x in reg if x.layer == layer]:
            out.append(f"| `{layer}_{env}.{e.schema}.{e.table}` | {e.kind} | {e.owner_role} | {e.steward} | {e.grain} | {', '.join(e.consumers)} | {e.certification} |")
        out.append("")
    return "\n".join(out)
