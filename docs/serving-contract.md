# Serving contract (platinum)
Base path `/v1`. Auth: `X-Api-Key`. Consumers and tiers live in `serving.consumer_registry` (seeded from `config/consumers.toml`).

| Endpoint | Purpose |
|---|---|
| `GET /v1/health` | `200 {status, index_version}` or `503 no_active_index` |
| `GET /v1/search?q=&top_k=&product=&include_deprecated=` | ranked chunks with provenance |
| `GET /v1/context?q=&max_tokens=` | prompt-ready context blocks wrapped in `<<<CONTEXT n ...>>>` markers + citations |
| `GET /v1/documents/{document_id}` | all chunks of one document (404 if not visible to the caller) |

Result fields (exactly): `rank, chunk_id, document_id, article_id, article_version, score, text, citation, product, is_current, flags`.

Guarantees (tested by script 16, 22 checks): public tier never sees ticket documents or `injection_suspected` chunks; only current
versions unless an internal consumer asks; `include_deprecated` is internal only (403); identical query + index gives identical
chunks in identical order; the audit log stores a SHA-256 of the query, never the text; rate limits return `429` + `Retry-After`;
errors use `{error: {code, message, request_id}}`.
