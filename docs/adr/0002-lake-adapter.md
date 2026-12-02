# ADR 0002: One Lake adapter with two backends

Status: accepted

`src.lake.Lake` exposes execute/query/insert over DuckDB attached files or the MiniLake Databricks API. SQL is written once in the DuckDB dialect. Result types from MiniLake are restored from the manifest (`type_text`).
