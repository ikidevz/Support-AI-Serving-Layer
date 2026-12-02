"""The medallion standard as ten executable rules, M1-M10 (blueprint 6.5; each maps to a mistake from the video's list)."""
from __future__ import annotations

import copy
import re

from .snapshot import Snapshot

ENV_LAYER_TOKENS = {"dev", "test", "prod", "bronze", "silver", "gold", "platinum"}


def _reg(snap, layer=None):
    return [e for e in snap.registry if layer is None or e.layer == layer]


def m1(snap: Snapshot) -> list[str]:
    """Bronze is not a landfill: retention and disposition declared; nothing kept past the window; few retired indexes."""
    v = [f"bronze table {e.schema}.{e.table} has no retention/disposition" for e in _reg(snap, "bronze")
         if e.schema != "ops" and (e.retention_days <= 0 or not e.disposition)]
    if snap.bronze_overdue_rows:
        v.append(f"{snap.bronze_overdue_rows} processed bronze rows are older than the retention window")
    if snap.retired_versions > snap.kept_versions:
        v.append(f"{snap.retired_versions} retired index versions kept (limit {snap.kept_versions})")
    return v


def m2(snap: Snapshot) -> list[str]:
    """Bronze is organized by source system, never by business domain."""
    ok = set(snap.standard["sources"]) | set(snap.standard["platform_schemas"])
    return [f"bronze schema {sch!r} is not a declared source system" for (layer, cat, sch, tbl) in snap.objects
            if layer == "bronze" and sch not in ok]


def m3(snap: Snapshot) -> list[str]:
    """Source-system thinking stops at silver: names carry no source; gold never reads bronze."""
    src = [x for x in snap.standard["sources"] + snap.standard["vendor_names"]]
    v = []
    for layer, cat, sch, tbl in snap.objects:
        if layer in ("silver", "gold") and sch != "ops" and any(x in sch or x in tbl for x in src):
            v.append(f"{layer} object {sch}.{tbl} is named after a source system")
    for out, inputs in snap.lineage:
        if out.startswith("gold_") and any(i.startswith("bronze_") for i in inputs):
            v.append(f"gold table {out} reads bronze ({', '.join(inputs)})")
    return v


def m4(snap: Snapshot) -> list[str]:
    """Silver has a defined purpose: entity / history / reference / reject; no marts."""
    v = [f"silver {e.schema}.{e.table} has kind {e.kind!r}" for e in _reg(snap, "silver") if e.kind not in snap.standard["silver_allowed_kinds"]]
    for layer, cat, sch, tbl in snap.objects:
        if layer == "silver" and any(tbl.startswith(p) for p in snap.standard["forbidden_in_silver_prefixes"]):
            v.append(f"silver table {sch}.{tbl} looks like a mart (prefix)")
    return v


def m5(snap: Snapshot) -> list[str]:
    """Gold is not 'whatever came after silver': every gold table passes the certification checklist."""
    v = []
    for e in _reg(snap, "gold"):
        if e.schema == "ops":
            continue
        miss = [name for name, ok in [("grain", e.grain), ("owner_role", e.owner_role), ("steward", e.steward), ("description", e.description),
                                      ("consumers", e.consumers), ("how_to_use", e.how_to_use), ("certified", e.certification == "certified"),
                                      ("no caveats", not e.caveats), ("no pii", not e.contains_pii), ("freshness sla", e.freshness_sla_hours is not None)] if not ok]
        if miss:
            v.append(f"gold {e.schema}.{e.table} fails certification: {', '.join(miss)}")
    if "G-01" not in snap.dq_passed:
        v.append("no passing reconciliation (G-01) recorded for gold")
    return v


def m6(snap: Snapshot) -> list[str]:
    """Analysts and business users never work from raw layers."""
    acc, v = snap.standard["access"], []
    for role, grants in acc.items():
        if role not in ("data_engineer", "platform_admin") and grants["bronze"] != "none":
            v.append(f"role {role} has {grants['bronze']} on bronze")
    for role in ("analyst", "business_user"):
        if acc.get(role, {}).get("silver") != "none":
            v.append(f"role {role} has access to silver")
        if acc.get(role, {}).get("platinum") != "none":
            v.append(f"role {role} has access to platinum")
    return v


def m7(snap: Snapshot) -> list[str]:
    """One naming convention: catalog = layer + environment; schemas carry no layer, environment or source/domain mix."""
    pat = re.compile(snap.standard["catalog_pattern"])
    v = [f"catalog {c!r} does not match <layer>_<env>" for c in snap.catalogs if not pat.match(c)]
    domains = set(snap.standard["domains"] + snap.standard["subject_areas"])
    for layer, cat, sch, tbl in snap.objects:
        if set(sch.split("_")) & ENV_LAYER_TOKENS:
            v.append(f"schema {sch!r} carries an environment or layer token")
        if layer == "bronze" and sch in domains:
            v.append(f"bronze schema {sch!r} is a business domain")
    return v


def m8(snap: Snapshot) -> list[str]:
    """Every layer has an owner: all live tables are registered with owner and steward; serving tables name consumers."""
    v = []
    live = {(layer, sch, tbl) for layer, cat, sch, tbl in snap.objects}
    reg = {e.key for e in snap.registry}
    v += [f"live table {k[0]}.{k[1]}.{k[2]} is not in the registry" for k in sorted(live - reg)]
    v += [f"registry entry {k[0]}.{k[1]}.{k[2]} has no live table" for k in sorted(reg - live)]
    for e in snap.registry:
        if not e.owner_role or not e.steward:
            v.append(f"{e.layer}.{e.schema}.{e.table} has no owner or steward")
        if e.layer == "platinum" and e.kind == "serving" and not e.consumers:
            v.append(f"platinum table {e.table} names no consumers")
    return v


def m9(snap: Snapshot) -> list[str]:
    """Governance is default behavior: PII columns have masking entries, tables have lineage, contract bumps cite an ADR."""
    v = []
    for e in snap.registry:
        for col in e.pii_columns:
            if col not in snap.masking_columns:
                v.append(f"{e.schema}.{e.table}: PII column {col} has no masking profile entry")
        if e.contract_version > snap.standard["contract"]["version"] and not e.adr_ref:
            v.append(f"{e.schema}.{e.table}: contract version {e.contract_version} has no ADR reference")
    have = {o for o, _ in snap.lineage}
    for layer, cat, sch, tbl in snap.objects:
        if sch != "ops" and layer in ("bronze", "silver", "gold") or (layer == "platinum" and tbl in ("kb_chunk", "ticket_chunk")):
            if f"{cat}.{sch}.{tbl}" not in have:
                v.append(f"{cat}.{sch}.{tbl} has no lineage record")
    return v


def m10(snap: Snapshot) -> list[str]:
    """AI-ready outputs sit on certified gold only; nothing in production reads a sandbox."""
    certified = {f"{e.layer}.{e.schema}.{e.table}" for e in snap.registry if e.layer == "gold" and e.certification == "certified"}
    v = []
    for out, inputs in snap.lineage:
        if out.split("_")[0] == "platinum":
            for i in inputs:
                cat, sch, tbl = i.split(".")
                if f"{cat.rsplit('_', 1)[0]}.{sch}.{tbl}" not in certified:
                    v.append(f"platinum table {out} reads {i}, which is not certified gold")
        if any(i.startswith("sandbox_") for i in inputs):
            v.append(f"{out} reads a sandbox table")
    return v


RULES = {"M1": m1, "M2": m2, "M3": m3, "M4": m4, "M5": m5, "M6": m6, "M7": m7, "M8": m8, "M9": m9, "M10": m10}
TITLES = {"M1": "bronze is not a landfill", "M2": "bronze organized by source", "M3": "source thinking stops at silver",
          "M4": "silver has a purpose", "M5": "gold is certified", "M6": "no analysts on raw layers",
          "M7": "one naming convention", "M8": "every layer has an owner", "M9": "governance is default",
          "M10": "AI on certified gold"}


def lint(snap: Snapshot) -> dict[str, list[str]]:
    return {k: fn(snap) for k, fn in RULES.items()}


def broken_copies(snap: Snapshot) -> dict[str, Snapshot]:
    """Negative fixtures (O14): one seeded violation per rule. Every rule must catch its own."""
    out = {}

    def mk(rule, fn):
        c = copy.deepcopy(snap)
        fn(c)
        out[rule] = c

    mk("M1", lambda c: setattr(c, "bronze_overdue_rows", 45))
    mk("M2", lambda c: c.objects.append(("bronze", f"bronze_{c.settings_env}", "support", "ticket")))
    mk("M3", lambda c: c.lineage.append((f"gold_{c.settings_env}.support_analytics.x", [f"bronze_{c.settings_env}.helpdesk.ticket"])))
    mk("M4", lambda c: c.objects.append(("silver", f"silver_{c.settings_env}", "support", "agg_tickets")))
    mk("M5", lambda c: setattr(next(e for e in c.registry if e.layer == "gold" and e.schema != "ops"), "certification", "candidate"))
    mk("M6", lambda c: c.standard["access"]["analyst"].__setitem__("bronze", "read"))
    mk("M7", lambda c: c.catalogs.append("dev_gold"))
    mk("M8", lambda c: setattr(next(e for e in c.registry if e.layer == "silver"), "owner_role", ""))
    mk("M9", lambda c: next(e for e in c.registry if e.table == "customer").pii_columns.append("customer.ssn"))
    mk("M10", lambda c: c.lineage.append((f"platinum_{c.settings_env}.serving.kb_chunk", [f"silver_{c.settings_env}.support.ticket_message"])))
    return out
