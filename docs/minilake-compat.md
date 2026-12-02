# Does this run on MiniLake? (tested, not assumed)

[MiniLake](https://dmux.github.io/minilake) is a local emulator of the Databricks REST API (Unity Catalog, SQL warehouses,
statement execution), backed by DuckDB, one DuckDB database per catalog. Version tested: `minilake 1.9.3`, `databricks-sdk`.

**Verdict: the lake layers (bronze, silver, gold) run on MiniLake and give identical results to the DuckDB backend.
Platinum cannot: it needs PostgreSQL + pgvector, and MiniLake's Vector Search endpoints return `501 NOT_IMPLEMENTED`.**

| Blueprint need | On MiniLake | Evidence |
|---|---|---|
| Catalog = layer + environment (`bronze_dev`, `silver_dev` ...) | Works. Catalogs and schemas created through the SDK | `Lake.ensure_platform()` |
| Three-part names, cross-catalog `CREATE TABLE AS SELECT` (gold from silver) | Works | gold build, 6 tables |
| DuckDB SQL dialect (`arg_min`, `sha256`, `make_date`, `INTERVAL`, `list` types) | Works (it *is* DuckDB underneath) | `sql/lake/*.sql` run unchanged |
| `COMMENT ON TABLE` ownership stamps | Works | script 17 stamps 35 tables |
| `information_schema` for lint | Use `system.information_schema` | `Lake.list_tables()` |
| Reset between runs | `catalogs.delete(force=True)` works; `reset_everything` verifies the catalogs are gone and fails loudly otherwise | `Lake.drop_everything` |
| Bulk load | ~12k rows x 400 chars through batched `INSERT ... VALUES` in seconds; 200k-row CTAS in 0.09 s | probe scripts |
| Result types | Most values arrive as strings; list columns arrive as a string `"['a','b']"`. Restored from the manifest's `type_text` | `lake._coerce` |
| Vector search / embeddings in the lake | **Not available (501)** | `GET /api/2.0/vector-search/endpoints` |
| Access control for the declared privilege matrix | MiniLake permissions are allow-all, so the matrix is **linted statically (M6), not enforced** | MiniLake docs |

Same pipeline, same seeds, both backends (day 1, re-verified after the gold-layer fix): 5,191 messages cleaned, 7 duplicates collapsed,
3 held, 3 rejected, 1,414 ai-ready documents, 2,901 chunks (96 re-embedded). Serving contract 22/22, standard lint 10/10 and the
OLTP-to-OLAP reconciliation 22/22 on both.

## Run it
```bash
python3 sai.py install --minilake
minilake --port 8000                      # separate terminal (set MINILAKE_JOB_EXECUTOR=subprocess if Docker is absent)
export SAI_LAKE_BACKEND=minilake SAI_MINILAKE_HOST=http://localhost:8000
python3 sai.py run --fresh --lake minilake
```
`SAI_LAKE_BACKEND=duckdb` (default) needs no server. Platinum always uses PostgreSQL + pgvector.
