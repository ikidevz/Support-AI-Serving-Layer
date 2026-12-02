# Is the blueprint based on the video?

Video: *The Medallion Architecture Most Teams Get Wrong (And What It Costs)* (https://www.youtube.com/watch?v=uNtMetMNVgw).
Checked against the transcript supplied with the blueprint (16 chapters).

**Yes.** The standard in `config/standard.toml` and the lint rules M1-M10 reproduce the video's structure; the blueprint adds a
concrete AI-support use case on top of it. Where the code departs from the video, it is listed below.

| Video chapter | What the video says | Where it lives here |
|---|---|---|
| 3 Catalog naming | catalog = layer + environment | `settings.Names.catalog`, rule M7 |
| 4 Schemas | bronze by source system; silver/gold/platinum by business domain | `standard.toml` sources/domains, rules M2, M3, M7 |
| 5 Bronze | controlled raw intake; not a landfill | `pipeline/bronze.py`, rule M1 |
| 6 Silver | dedupe, conform, reusable logic, "can a new source feed these tables?" | `pipeline/silver.py`, checks S-01..S-07 |
| 7 Gold | trusted data as a product; "no caveat speech" | `sql/lake/gold.sql`, certification, rule M5, G-01..G-04 |
| 8 Platinum | system and AI-ready serving, tightly governed, named consumers | `platinum/`, `api/`, `consumer_registry`, rule M10 |
| 9 Ownership | per-layer owners | `config/registry/table_registry.toml`, rule M8 |
| 10 Access | bronze tight, silver controlled, gold broad, platinum by use case, sandboxes separate | `[access.*]` in `standard.toml`, rule M6, `sandbox_<env>` |
| 11 Governance | default behavior, not a deck | `masking_profile.yaml`, lineage, lint run in script 17, rule M9 |
| 13 Quality checks | per-layer checks | `quality/checks.py`, P-01..P-06 |
| 14 Ten mistakes | the ten repeatable offenders | rules M1-M10, one seeded violation each (`standard/rules.broken_copies`) |
| 15-16 Blueprint, one-pager | naming template, owner matrix, access checklist, governance checklist, when platinum | `docs/standard/`, `docs/data-catalog.md` |

## Where this code departs from the video
1. **Platform.** The video is Databricks / Unity Catalog oriented. This repo uses DuckDB (or MiniLake) for the lake and PostgreSQL + pgvector for platinum.
2. **Platinum schema name.** The video names platinum schemas after business areas (customer, sales, ai). Here the only platinum schema is `serving` (named for its purpose).
3. **Platinum scope.** The video's platinum also covers reverse ETL, low-latency application payloads and master entities. Only AI retrieval serving is implemented.
4. **Access on silver.** The video lets "select citizen analysts" into silver. The declared matrix is stricter: analysts and business users have no silver access.
5. **`ops` schema in bronze.** The video says bronze schemas are source systems. Operational tables (file registry, purge register) need a home, so `ops` is declared a platform schema (exempt from M2/M3).
6. **Semantic layer.** Declared as optional in the standard, not built (the video says "if you manage that in your platform").
7. **Not from the video.** Retention windows, the erasure design, hybrid retrieval, the evaluation gate and the synthetic data generator are the blueprint's own additions.
