# Architecture overview

## Data flow
```mermaid
flowchart LR
  subgraph SRC["Source systems"]
    OLTP[("Postgres<br/>helpdesk_oltp")]
    KB["Knowledge-base files<br/>(JSON)"]
    PC["Product catalog files<br/>(CSV)"]
  end
  subgraph LAKE["Lake: DuckDB files or MiniLake"]
    B["bronze_env<br/>raw intake + lineage"]
    S["silver_env<br/>cleaned, masked, deduplicated"]
    G["gold_env<br/>certified marts +<br/>ai_ready_document"]
  end
  subgraph SERVE["Serving: PostgreSQL + pgvector"]
    P["platinum_env<br/>chunks + embeddings<br/>blue/green index versions"]
    API["FastAPI<br/>/v1/search  /v1/context"]
  end
  OLTP -->|"05 watermark extract"| B
  KB --> B
  PC --> B
  B -->|"08 build_silver"| S
  S -->|"10 build_gold"| G
  G -->|"12 build index"| P
  P --> API
  B -. "07 erasure rewrite" .-> B
  S -. "S-01..S-07" .-> S
  G -. "G-01..G-05" .-> G
  OLTP -. "18 reconcile (count + content)" .-> G
```

## Promotion gate (platinum)
```mermaid
flowchart TD
  C["12 build candidate index"] --> P{"P-01..P-06<br/>chunks, PII re-scan, vectors, lineage"}
  P -- fail --> X["Blocked"]
  P -- pass --> E["13 evaluate: quality, canaries,<br/>PII, tier isolation, latency"]
  E --> T{"14 gate: thresholds set and met?"}
  T -- yes --> A["Atomic swap: candidate becomes active,<br/>previous version retired but kept"]
  T -- no --> H["Held back: current index keeps serving"]
  A --> R["rollback_index.py restores the previous version"]
```

## Layer contracts
| Layer | Catalog | Schemas are named for | Contract |
|---|---|---|---|
| Bronze | `bronze_<env>` | the **source system** (`helpdesk`, `knowledge_base`, `product_catalog`) | Raw rows as extracted, plus lineage columns. Append-only; rewritten only by the erasure step. |
| Silver | `silver_<env>` | the **business domain** (`support`, `knowledge`, `product`) | Latest version per key, cleaned, PII masked, near-duplicates flagged, rejects kept with a reason code. |
| Gold | `gold_<env>` | the **subject area** (`support_analytics`, `knowledge_health`) | Certified data products with an owner, grain and consumers. Reads silver only. |
| Platinum | `platinum_<env>` (PostgreSQL) | its purpose (`serving`) | A versioned, evaluated index with a tier-aware API contract. Reads certified gold only. |

`<env>` is `dev`, `test` or `prod`. Every name is built by one function, `settings.Names`.

## Why two stores
The lake layers are batch-built and rebuilt by key. Platinum needs vector search, transactional index swaps and millisecond reads, which a lake emulator does not give
(MiniLake answers `501` for Vector Search). See ADR 0001 and `docs/minilake-compat.md`.

## Where the guarantees live
| Guarantee | Enforced by |
|---|---|
| No PII in anything served | masking in silver; `verify` re-scan at S-04 and P-02; canary and PII scan at evaluation |
| Erased people disappear everywhere | script 07 (bronze files and tables), silver flag, index sweep across every retained version |
| Public tier never sees internal text | tier filter in SQL, injection filter, contract tests (script 16), evaluation count must be 0 |
| Nothing lost or altered end to end | script 18 reconciliation against the source database |
| A bad index never goes live | candidate checks, evaluation thresholds, atomic swap, rollback |
| The standard cannot silently decay | lint rules M1-M10, each proven able to fail |
