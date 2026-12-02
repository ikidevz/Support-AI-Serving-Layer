# ADR 0001: Lake layers and serving store are separate

Status: accepted

The lake layers (bronze, silver, gold) live in DuckDB-compatible catalogs; platinum lives in PostgreSQL with pgvector. Platinum needs vector search, transactional blue/green swaps and low-latency reads, which the lake does not provide (MiniLake returns 501 for vector search).
