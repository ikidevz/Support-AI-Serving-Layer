# ADR 0005: Exact vector search plus full-text, fused by RRF

Status: accepted

Candidates: top 50 vectors (exact scan at dev scale; hnsw/ivfflat optional via settings) and top 50 full-text matches (OR query). Reciprocal rank fusion, max 2 chunks per document, deterministic tie-break by chunk_id. With the hashing stand-in, keyword search alone beat hybrid; re-measure with a real model before choosing.
