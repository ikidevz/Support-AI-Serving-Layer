"""Bronze: controlled raw intake with lineage (script 06) and the erasure rewrite (script 07)."""
from __future__ import annotations

import csv
import glob
import hashlib
import json
import tomllib
from datetime import date, timedelta
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from ..lake import Lake, lit
from ..settings import ROOT, Settings

LINEAGE = {"_source_file", "_ingest_ts", "_batch_id"}


def sha256_file(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def discover(s: Settings) -> list[tuple[Path, str]]:
    """(file, target table key) for every landing file, in a stable order."""
    found = []
    for f in sorted(glob.glob(str(s.path("extracts", "helpdesk", "*.parquet")))):
        found.append((Path(f), "helpdesk." + Path(f).name.rsplit("_", 2)[0]))
    for f in sorted(glob.glob(str(s.path("source_files", "knowledge_base", "*.json")))):
        name = Path(f).name
        found.append((Path(f), "knowledge_base." + ("article_version" if name.startswith("article_versions_") else "article")))
    for f in sorted(glob.glob(str(s.path("source_files", "product_catalog", "*.csv")))):
        found.append((Path(f), "product_catalog." + Path(f).name.rsplit("_", 1)[0]))
    return found


def approved_drift() -> set[str]:
    p = ROOT / "config" / "approved_drift.toml"
    return set(tomllib.loads(p.read_text()).get("approve_drift", [])) if p.exists() else set()


def read_file(path: Path, key: str) -> tuple[list[str], list[tuple]]:
    """Return (source column names in file, rows as dict list)."""
    if path.suffix == ".parquet":
        t = pq.read_table(path)
        return t.column_names, t.to_pylist()
    if path.suffix == ".json":
        rows = json.loads(path.read_text())
        cols = list(rows[0].keys()) if rows else []
        return cols, rows
    with open(path, newline="") as f:
        rd = csv.DictReader(f)
        rows = list(rd)
        return rd.fieldnames or [], rows


def table_columns(lake: Lake, fq: str) -> list[str]:
    cat, sch, tbl = fq.split(".")
    info = "system.information_schema.columns" if lake.backend == "minilake" else "information_schema.columns"
    rows = lake.query(f"SELECT column_name FROM {info} WHERE table_catalog='{cat}' AND table_schema='{sch}' "
                      f"AND table_name='{tbl}' ORDER BY ordinal_position")
    return [r["column_name"] for r in rows]


def load_bronze(ctx) -> dict:
    s, lake, names = ctx.s, ctx.lake, ctx.names
    reg = names.fq("bronze", "ops", "file_registry")
    done = {r["file_path"] for r in lake.query(f"SELECT file_path FROM {reg}")}
    approved = approved_drift()
    from ..runtime import Blocked
    # B-02: every registered file must still exist unchanged; otherwise the registry belongs to a different run
    # (stale lake state after an incomplete reset, or a landing file that was altered outside the erasure process)
    for r in lake.query(f"SELECT file_path, checksum FROM {reg}"):
        f = s.root / r["file_path"]
        if not f.exists():
            raise Blocked(f"B-02: registered file {r['file_path']} is missing; the lake holds data from another run. Run scripts/reset_everything.py --yes")
        if sha256_file(f) != r["checksum"]:
            raise Blocked(f"B-02: registered file {r['file_path']} changed since it was loaded (only the erasure step may rewrite landing files)")
    stats = {"files": 0, "rows": 0, "skipped": 0, "drift": 0}
    per_table: dict[str, int] = {}
    for i, (path, key) in enumerate(discover(s)):
        rel = str(path.relative_to(s.root))
        if rel in done:
            stats["skipped"] += 1
            continue
        fq = names.fq("bronze", *key.split("."))
        have = [c for c in table_columns(lake, fq) if c not in LINEAGE]
        cols, rows = read_file(path, key)
        unknown = [c for c in cols if c not in have and c not in approved]
        if unknown:                                               # B-03 schema drift
            lake.execute(f"INSERT INTO {names.fq('silver', 'ops', 'schema_drift_events')} VALUES "
                         f"({lit(ctx.run_id)},{lit(key)},{lit(','.join(unknown))},FALSE,{lit(ctx.sim_now)})")
            stats["drift"] += 1
            from ..runtime import Blocked
            raise Blocked(f"schema drift in {rel}: unknown fields {unknown} (add to config/approved_drift.toml to accept)")
        ingest_ts = ctx.sim_now + timedelta(seconds=i)
        out_rows = []
        for r in rows:
            row = []
            for c in have:
                v = r.get(c)
                if c in ("published_on", "deprecated_on", "created_on") and isinstance(v, str):
                    v = date.fromisoformat(v)
                row.append(v)
            out_rows.append(row + [rel, ingest_ts, ctx.batch])
        n = lake.insert(fq, have + ["_source_file", "_ingest_ts", "_batch_id"], out_rows)
        got = int(lake.scalar(f"SELECT count(*) FROM {fq} WHERE _source_file = {lit(rel)}"))
        if got != len(rows):                                      # B-01
            from ..runtime import Blocked
            raise Blocked(f"B-01: {rel}: file has {len(rows)} rows, bronze has {got}")
        lake.execute(f"INSERT INTO {reg} VALUES ({lit(rel)},{lit(sha256_file(path))},{n},{lit(key)},{lit(ctx.batch)},{lit(ingest_ts)})")
        stats["files"] += 1
        stats["rows"] += n
        per_table[key] = per_table.get(key, 0) + n
    for key, n in per_table.items():
        ctx.lineage("bronze", f"{names.fq('bronze', *key.split('.'))}", [f"source:{key.split('.')[0]}"], n)
    stats["expired_eligible"] = expired_eligible(ctx)
    return stats


def expired_eligible(ctx) -> int:
    """Bronze rows older than the retention window (disposition report). Deletion is a decision, never automatic:
    silver is rebuilt from bronze, so purging needs an incremental silver first (see docs/adr/0006)."""
    cutoff = ctx.sim_now - timedelta(days=ctx.s.bronze_retention_days)
    n = 0
    for t in ("helpdesk.ticket", "helpdesk.ticket_message", "knowledge_base.article_version"):
        n += int(ctx.lake.scalar(f"SELECT count(*) FROM {ctx.names.fq('bronze', *t.split('.'))} WHERE _ingest_ts < {lit(cutoff)}") or 0)
    return n


# ----------------------------------------------------------------------------------------------- erasure
ERASED = "[ERASED]"


def erased_customers(ctx) -> list[int]:
    """Customers whose latest bronze version has erased_at set."""
    t = ctx.names.fq("bronze", "helpdesk", "customer")
    rows = ctx.lake.query(
        f"SELECT customer_id FROM (SELECT customer_id, erased_at, row_number() OVER (PARTITION BY customer_id "
        f"ORDER BY updated_at DESC, _ingest_ts DESC) rn FROM {t}) WHERE rn = 1 AND erased_at IS NOT NULL ORDER BY 1")
    return [r["customer_id"] for r in rows]


def _in(ids: list[int]) -> str:
    return ",".join(str(int(i)) for i in ids)


def apply_erasures(ctx) -> dict:
    """Script 07: rewrite landing files and bronze rows of erased customers, recording each rewrite."""
    s, lake, names = ctx.s, ctx.lake, ctx.names
    ids = erased_customers(ctx)
    res = {"customers": len(ids), "files_rewritten": 0, "rows_redacted": 0, "table_rows": 0}
    if not ids:
        return res
    tk = names.fq("bronze", "helpdesk", "ticket")
    tickets = {r["ticket_id"] for r in lake.query(f"SELECT DISTINCT ticket_id FROM {tk} WHERE customer_id IN ({_in(ids)})")}
    cust = set(ids)
    reg = names.fq("bronze", "ops", "file_registry")
    purge = names.fq("bronze", "ops", "bronze_purge_register")
    next_id = int(lake.scalar(f"SELECT coalesce(max(purge_id),0) FROM {purge}") or 0) + 1
    for f in sorted(glob.glob(str(s.path("extracts", "helpdesk", "*.parquet")))):
        path = Path(f)
        table = path.name.rsplit("_", 2)[0]
        t = pq.read_table(path)
        rows = t.to_pylist()
        changed = 0
        for r in rows:
            if table == "customer" and r["customer_id"] in cust:
                new = {"first_name": ERASED, "last_name": ERASED, "email_address": None, "phone": None}
            elif table == "ticket" and r["customer_id"] in cust:
                new = {"subject": ERASED}
            elif table == "ticket_message" and r["ticket_id"] in tickets:
                new = {"body": ERASED}
            else:
                continue
            if any(r[k] != v for k, v in new.items()):
                r.update(new)
                changed += 1
        if not changed:
            continue
        before = sha256_file(path)
        tmp = path.with_suffix(".tmp")
        pq.write_table(pa.Table.from_pylist(rows, schema=t.schema), tmp)
        tmp.replace(path)
        after = sha256_file(path)
        rel = str(path.relative_to(s.root))
        lake.execute(f"INSERT INTO {purge} VALUES ({next_id},{lit(rel)},{changed},{lit(before)},{lit(after)},'erasure',{len(ids)},{lit(ctx.sim_now)})")
        lake.execute(f"UPDATE {reg} SET checksum={lit(after)} WHERE file_path={lit(rel)}")
        next_id += 1
        res["files_rewritten"] += 1
        res["rows_redacted"] += changed
    # the same redaction inside the bronze tables
    cu, mt = names.fq("bronze", "helpdesk", "customer"), names.fq("bronze", "helpdesk", "ticket_message")
    lake.execute(f"UPDATE {cu} SET first_name={lit(ERASED)}, last_name={lit(ERASED)}, email_address=NULL, phone=NULL "
                 f"WHERE customer_id IN ({_in(ids)})")
    lake.execute(f"UPDATE {tk} SET subject={lit(ERASED)} WHERE customer_id IN ({_in(ids)})")
    if tickets:
        lake.execute(f"UPDATE {mt} SET body={lit(ERASED)} WHERE ticket_id IN ({_in(sorted(tickets))})")
    res["tickets"] = len(tickets)
    return res


def erased_text_left(ctx) -> int:
    """B-04: rows of erased customers that still hold personal text."""
    ids = erased_customers(ctx)
    if not ids:
        return 0
    names, lake = ctx.names, ctx.lake
    tk = names.fq("bronze", "helpdesk", "ticket")
    n = int(lake.scalar(f"SELECT count(*) FROM {names.fq('bronze', 'helpdesk', 'customer')} WHERE customer_id IN ({_in(ids)}) "
                        f"AND (first_name <> {lit(ERASED)} OR last_name <> {lit(ERASED)} OR email_address IS NOT NULL OR phone IS NOT NULL)") or 0)
    n += int(lake.scalar(f"SELECT count(*) FROM {tk} WHERE customer_id IN ({_in(ids)}) AND subject <> {lit(ERASED)}") or 0)
    n += int(lake.scalar(f"SELECT count(*) FROM {names.fq('bronze', 'helpdesk', 'ticket_message')} WHERE body <> {lit(ERASED)} AND ticket_id IN "
                         f"(SELECT ticket_id FROM {tk} WHERE customer_id IN ({_in(ids)}))") or 0)
    return n
