"""Lake adapter for bronze / silver / gold (and sandbox).

Two interchangeable backends behind one small interface:
  * duckdb   : one attached DuckDB file per catalog (the blueprint default)
  * minilake : the MiniLake Databricks-API emulator, driven through databricks-sdk statement execution
Both speak the DuckDB SQL dialect and three-part names such as silver_dev.support.ticket.
Platinum is NOT here: it lives in PostgreSQL + pgvector (MiniLake's Vector Search answers 501).
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterable, Sequence

from .settings import ROOT, Names, Settings, sql_names

PLATFORM_SCHEMAS = {
    "bronze": ["helpdesk", "knowledge_base", "product_catalog", "ops"],
    "silver": ["support", "knowledge", "product", "ops"],
    "gold": ["support_analytics", "knowledge_health", "ops"],
    "sandbox": ["experiments"],
}

_FQ = re.compile(r"\b([a-z]+_(?:dev|test|prod))\.([a-z_]+)\.([a-z_0-9]+)\b")


def lit(v: Any) -> str:
    """SQL literal (DuckDB dialect)."""
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, (int,)):
        return str(v)
    if isinstance(v, (float, Decimal)):
        return "NULL" if v != v else str(v)
    if isinstance(v, datetime):
        return f"TIMESTAMP '{v.strftime('%Y-%m-%d %H:%M:%S.%f')}'"
    if isinstance(v, date):
        return f"DATE '{v.isoformat()}'"
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(lit(x) for x in v) + "]"
    if isinstance(v, dict):
        v = json.dumps(v, default=str, sort_keys=True)
    s = str(v).replace("\x00", "").replace("'", "''")
    return f"'{s}'"


def lineage_inputs(sql: str) -> list[str]:
    """Tables read by a statement: every catalog.schema.table token after FROM or JOIN."""
    found = []
    for m in re.finditer(r"\b(?:from|join)\s+([a-z_]+_(?:dev|test|prod)\.[a-z_]+\.[a-z_0-9]+)", sql, re.I):
        t = m.group(1).lower()
        if t not in found:
            found.append(t)
    return found


class Lake:
    def __init__(self, settings: Settings):
        self.s = settings
        self.names = Names(settings)
        self.backend = settings.lake_backend
        self.sqlmap = sql_names(settings)
        if self.backend == "duckdb":
            self._init_duckdb()
        elif self.backend == "minilake":
            self._init_minilake()
        else:
            raise ValueError(f"unknown lake_backend {self.backend!r}")

    # ------------------------------------------------------------------ duckdb
    def _init_duckdb(self):
        import duckdb
        self._con = duckdb.connect()
        d = self.s.path("lake")
        d.mkdir(parents=True, exist_ok=True)
        for cat in self.names.lake_catalogs():
            self._con.execute(f"ATTACH '{d / (cat + '.duckdb')}' AS {cat}")

    # ------------------------------------------------------------------ minilake
    def _init_minilake(self):
        from databricks.sdk import WorkspaceClient
        self._w = WorkspaceClient(host=self.s.minilake_host, token=self.s.minilake_token)
        whs = list(self._w.warehouses.list())
        if not whs:
            self._w.warehouses.create(name="support-ai", cluster_size="Small")
            whs = list(self._w.warehouses.list())
        self._wh = whs[0].id

    def _ml_run(self, sql: str):
        r = self._w.statement_execution.execute_statement(warehouse_id=self._wh, statement=sql,
                                                          wait_timeout="50s")
        st = r.status.state.value
        if st != "SUCCEEDED":
            msg = r.status.error.message if r.status.error else st
            raise RuntimeError(f"minilake statement failed: {msg}\n{sql[:300]}")
        return r

    # ------------------------------------------------------------------ interface
    def execute(self, sql: str) -> None:
        sql = self._fmt(sql)
        if self.backend == "duckdb":
            self._con.execute(sql)
        else:
            self._ml_run(sql)

    def query(self, sql: str) -> list[dict]:
        sql = self._fmt(sql)
        if self.backend == "duckdb":
            cur = self._con.execute(sql)
            cols = [d[0] for d in cur.description]
            return [dict(zip(cols, row)) for row in cur.fetchall()]
        r = self._ml_run(sql)
        cols = [c.name for c in (r.manifest.schema.columns or [])]
        types = [((c.type_text or (c.type_name.value if c.type_name else "STRING")).upper())
                 for c in (r.manifest.schema.columns or [])]
        rows = list(r.result.data_array or []) if r.result else []
        chunk = r.result.next_chunk_index if r.result else None
        while chunk is not None:
            nxt = self._w.statement_execution.get_statement_result_chunk_n(r.statement_id, chunk)
            rows.extend(nxt.data_array or [])
            chunk = nxt.next_chunk_index
        return [dict(zip(cols, (_coerce(v, t) for v, t in zip(row, types)))) for row in rows]

    def scalar(self, sql: str):
        rows = self.query(sql)
        return next(iter(rows[0].values())) if rows else None

    def _fmt(self, sql: str) -> str:
        for k, v in self.sqlmap.items():
            sql = sql.replace("{" + k + "}", v)
        return sql

    # ------------------------------------------------------------------ platform setup
    def ensure_platform(self) -> None:
        for layer, schemas in PLATFORM_SCHEMAS.items():
            cat = self.names.sandbox if layer == "sandbox" else self.names.catalog(layer)
            if self.backend == "duckdb":
                for sch in schemas:
                    self._con.execute(f"CREATE SCHEMA IF NOT EXISTS {cat}.{sch}")
            else:
                existing = {c.name for c in self._w.catalogs.list()}
                if cat not in existing:
                    self._w.catalogs.create(name=cat)
                have = {x.name for x in self._w.schemas.list(catalog_name=cat)}
                for sch in schemas:
                    if sch not in have:
                        self._w.schemas.create(name=sch, catalog_name=cat)
        self.run_sql_file(ROOT / "sql" / "lake" / "ops.sql")
        self.run_sql_file(ROOT / "sql" / "lake" / "bronze.sql")

    def run_sql_file(self, path: Path) -> None:
        text = self._fmt(Path(path).read_text())
        for stmt in [s.strip() for s in re.split(r";\s*(?:\n|$)", text) if s.strip()]:
            self.execute(stmt)

    # ------------------------------------------------------------------ data helpers
    def insert(self, fq: str, columns: Sequence[str], rows: Iterable[Sequence[Any]], max_bytes: int = 300_000) -> int:
        cols = ", ".join(columns)
        head = f"INSERT INTO {fq} ({cols}) VALUES "
        buf: list[str] = []
        size = len(head)
        n = 0
        for row in rows:
            tup = "(" + ", ".join(lit(v) for v in row) + ")"
            if buf and size + len(tup) > max_bytes:
                self.execute(head + ",".join(buf))
                buf, size = [], len(head)
            buf.append(tup)
            size += len(tup) + 1
            n += 1
        if buf:
            self.execute(head + ",".join(buf))
        return n

    def replace_table(self, fq: str, ddl_columns: str, columns: Sequence[str], rows: Iterable[Sequence[Any]]) -> int:
        self.execute(f"DROP TABLE IF EXISTS {fq}")
        self.execute(f"CREATE TABLE {fq} ({ddl_columns})")
        return self.insert(fq, columns, rows)

    def count(self, fq: str) -> int:
        return int(self.scalar(f"SELECT count(*) FROM {fq}") or 0)

    def table_exists(self, fq: str) -> bool:
        cat, sch, tbl = fq.split(".")
        n = self.scalar(f"SELECT count(*) FROM system.information_schema.tables WHERE table_catalog='{cat}' "
                        f"AND table_schema='{sch}' AND table_name='{tbl}'") if self.backend == "minilake" else \
            self.scalar(f"SELECT count(*) FROM information_schema.tables WHERE table_catalog='{cat}' "
                        f"AND table_schema='{sch}' AND table_name='{tbl}'")
        return bool(n)

    def list_tables(self) -> list[tuple[str, str, str]]:
        out = []
        for cat in [self.names.catalog(x) for x in ("bronze", "silver", "gold")]:
            if self.backend == "duckdb":
                rows = self.query("SELECT table_schema, table_name FROM information_schema.tables "
                                  f"WHERE table_catalog='{cat}' AND table_schema <> 'information_schema'")
            else:
                rows = self.query("SELECT table_schema, table_name FROM system.information_schema.tables "
                                  f"WHERE table_catalog='{cat}' AND table_schema <> 'information_schema'")
            out += [(cat, r["table_schema"], r["table_name"]) for r in rows]
        return sorted(out)

    def comment_table(self, fq: str, text: str) -> None:
        self.execute(f"COMMENT ON TABLE {fq} IS {lit(text)}")

    def close(self) -> None:
        """Release the DuckDB file locks (DuckDB allows one writer process at a time)."""
        if self.backend == "duckdb":
            try:
                self._con.close()
            except Exception:
                pass

    def drop_everything(self) -> None:
        """Delete every lake catalog and VERIFY it is gone (a silent failure here leaves stale bronze state behind)."""
        if self.backend == "duckdb":
            for cat in self.names.lake_catalogs():
                p = self.s.path("lake", cat + ".duckdb")
                try:
                    self._con.execute(f"DETACH {cat}")
                except Exception:
                    pass
                for f in (p, Path(str(p) + ".wal")):
                    f.unlink(missing_ok=True)
            leftover = [c for c in self.names.lake_catalogs() if self.s.path("lake", c + ".duckdb").exists()]
        else:
            import time
            for attempt in range(3):
                existing = {c.name for c in self._w.catalogs.list()}
                for cat in self.names.lake_catalogs():
                    if cat in existing:
                        try:
                            self._w.catalogs.delete(name=cat, force=True)
                        except Exception as e:
                            print(f"warning: could not delete catalog {cat} (attempt {attempt + 1}): {e}")
                leftover = [c for c in self.names.lake_catalogs() if c in {x.name for x in self._w.catalogs.list()}]
                if not leftover:
                    break
                time.sleep(1)
        if leftover:
            raise RuntimeError(f"reset incomplete: lake catalogs still exist: {leftover}")


def _coerce(v: Any, t: str) -> Any:
    """MiniLake returns most values as strings; restore Python types from the manifest's type_text."""
    if v is None or not isinstance(v, str):
        return v
    try:
        if t in ("INT", "INTEGER", "LONG", "BIGINT", "SHORT", "SMALLINT", "TINYINT", "BYTE"):
            return int(v)
        if t in ("DOUBLE", "FLOAT", "REAL"):
            return float(v)
        if t.startswith("DECIMAL"):
            return Decimal(v)
        if t == "BOOLEAN":
            return v.lower() == "true"
        if t == "DATE":
            return date.fromisoformat(v[:10])
        if t.startswith("TIMESTAMP"):
            return datetime.fromisoformat(v.replace("Z", ""))
        if t.endswith("[]") or t.startswith(("ARRAY", "LIST")):
            import ast
            return list(ast.literal_eval(v))
        if t.startswith(("STRUCT", "MAP")) and v[:1] in "[{":
            return json.loads(v)
    except (ValueError, SyntaxError):
        return v
    return v
