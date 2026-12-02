# ADR 0007: Evaluation thresholds

Status: accepted (2026-12-02)

Thresholds were set from the measured baseline of index 1 using the `hashing` embedding backend (model `hashing-bow-384`), minus a margin of 0.03. Privacy and isolation limits are 0.

```json
{
  "measured": {
    "hit@5": 0.78,
    "mrr@10": 0.6273,
    "ndcg@10": 0.5476,
    "recall@5": 0.3817,
    "recall@10": 0.495
  },
  "latency_ms": {
    "p50": 22.9,
    "p95": 36.8,
    "p99": 44.9,
    "samples": 200
  },
  "comparison": {
    "hybrid": {
      "hit@5": 0.78,
      "mrr@10": 0.6273,
      "ndcg@10": 0.5476,
      "recall@5": 0.3817,
      "recall@10": 0.495
    },
    "vector": {
      "hit@5": 0.575,
      "mrr@10": 0.4168,
      "ndcg@10": 0.3708,
      "recall@5": 0.2517,
      "recall@10": 0.3583
    },
    "keyword": {
      "hit@5": 0.905,
      "mrr@10": 0.7857,
      "ndcg@10": 0.6954,
      "recall@5": 0.5133,
      "recall@10": 0.6283
    }
  }
}
```

If the embedding backend is `hashing`, these numbers only gate the stand-in. Re-record with a real model (spike S1).
