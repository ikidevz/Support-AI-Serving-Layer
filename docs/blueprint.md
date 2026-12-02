# Blueprint D (Final) — Support Knowledge AI Serving Layer (Platinum)

> Working repo name: `support-ai-serving-layer`
> One-line pitch: support tickets and knowledge-base articles move through `bronze → silver → gold`, then into a **platinum** serving layer built for machines: masked, chunked, embedded, versioned, evaluated, and exposed through a contract-tested retrieval API that a chatbot or agent-assist tool can call without ever touching raw sensitive data.
> How to read: sections 1 to 6 and 15 to 19 explain what and why; sections 7 to 14 give the exact data, rules, scripts, checks and milestones.

| | |
|---|---|
| **Pattern** | **OLTP-to-OLAP** from a helpdesk database (incremental extraction), then medallion plus a platinum serving layer: masking before the prompt path, chunking, embeddings, hybrid retrieval, versioned indexes, erasure propagation |
| **Platform** | Docker Compose: a PostgreSQL helpdesk database as the OLTP source, DuckDB catalogs for bronze/silver/gold, PostgreSQL + pgvector for platinum, FastAPI for serving |
| **Domain** | Customer support for a fictional software product (tickets, replies, knowledge articles, releases) |
| **Data** | 100% synthetic: generator fields plus a small **authored topic bank** that carries the meaning (section 7.2) |
| **Own libraries used** | IkiDataGenerator, Iki_PII_Masker |
| **Orchestration** | None now. Batch stages are numbered Python scripts run by name with one settings file; the API is a separate long-running service |
| **Build order** | Last and optional. A, B and C stand alone without it |
| **Document** | Final: blueprint and build specification merged in one file (single source of truth) |

**Contents**

- 1. Purpose and hiring signals
- 2. Ground rules (constraints you set)
- 3. The honest constraint: generated text has no meaning
- 4. Architecture
- 5. Tool stack
- 6. Medallion standard applied
- 7. Synthetic data design
- 8. Data models
- 9. Stage scripts, settings and rules (orchestration-ready)
- 10. Quality and test strategy
- 11. Repository structure (layout only)
- 12. Documentation deliverables
- 13. Milestones and exit criteria
- 14. Risks and day-one spikes
- 15. Orchestration-ready notes and production map
- 16. From design to codebase
- 17. How to run it, end to end
- 18. Interview talking points
- 19. Standard conformance checklist

---

## 1. Purpose and hiring signals

The video describes platinum as the layer where "the platform really starts to serve the rest of the business and other systems." This project makes that concrete.

**What it proves**

- You understand AI-ready data engineering: what must be true before text reaches a model (PII removal, deduplication, freshness, provenance).
- You design a **serving contract** (schema, guarantees, versioning, access tiers) and test it.
- You can evaluate retrieval objectively (recall, MRR, stale-hit rate) and compare keyword, vector and hybrid search.
- You manage index lifecycle: incremental re-embedding, blue/green promotion, rollback.
- You treat privacy as a measurable property (planted canary values never appear downstream).
- You run a real OLTP-to-OLAP-to-serving path, and you make a customer's erasure request travel all the way to the search index.

**Non-goals**

- No text generation, no LLM calls, no agent framework, no fine-tuning. The service returns context and citations; a consumer would generate answers.
- No hosted APIs or keys. Embeddings run locally.
- No orchestrator.

---

## 2. Ground rules (constraints you set)

1. Synthetic data only, from IkiDataGenerator (plus the authored topic bank, declared openly).
2. Only IkiDataGenerator and Iki_PII_Masker from your own tooling.
3. No Makefile and no command-line arguments. Each stage is a plain numbered Python script run by name; every choice lives in settings files; Docker Compose provides the services.
4. Orchestration-ready stages: each script reads the settings, does one job, can be re-run safely and leaves a run-ledger entry. Later, an orchestrator calls the same scripts in the same order.
5. The medallion standard from the video is applied in full and checked automatically (section 6: layer contracts, registry, certification, sandbox rule, source-swap drill and the ten-mistakes lint).

---

## 3. The honest constraint: generated text has no meaning

IkiDataGenerator's free-text fields (`sentences`, `paragraphs`) produce placeholder prose. Embedding models cannot learn or retrieve meaning from it, so a retrieval evaluation built on it would be meaningless.

**Design response**

- A small **authored topic bank** (about 30 support topics) provides the meaning: for each topic, several symptom phrasings, resolution steps, a product area, and an applicable version range. This is the only non-generated input; it is committed to the repo and described in the README.
- IkiDataGenerator supplies the context and the noise: `app_name`, `app_version`, `operating_system`, `browser`, `error_message`, `http_status_code`, `ticket_priority`, `incident_type`, `subject_line`, contact details, and `template` to assemble messages.
- Every ticket and article carries a **truth label** (`topic_id`, applicable product version). Relevance for evaluation is defined by that label: a ticket's relevant articles are the current articles for the same topic and version.
- Symptom phrasings in tickets and in articles are drawn from **different paraphrase sets**; otherwise the evaluation would only measure template matching, not retrieval.

### 3.1 Topic bank (`data/topic_bank/`)

Generated text has no meaning, so the meaning is authored. The bank has 30 topics. Each topic has: `topic_id`, `title`, `product_area`, `tags` (1 to 3 slugs), three **ticket phrasings** (how a customer says it), three **article phrasings** (how documentation says it), and three to five **resolution steps**.

**Authoring rules (checked by a bank lint)**

1. Ticket phrasings and article phrasings never share a sentence. For each pair, the share of overlapping content words (Jaccard, stop words removed) must be 0.5 or less.
2. Ticket phrasings are first person and conversational; article phrasings are impersonal and descriptive.
3. Resolution steps are imperative, one action each, 8 to 25 words.
4. Tags are lower-case slugs with hyphens and appear in the `topic_tag_map` reference.

**The 30 topics**

| ID | Title | Area | | ID | Title | Area |
|---|---|---|---|---|---|---|
| T01 | Password reset email not arriving | Accounts | | T16 | Search returns no results | Sync and data |
| T02 | Two-factor code not received | Security | | T17 | API returns 401 unauthorized | Integrations |
| T03 | Account locked after failed logins | Security | | T18 | API rate limit reached (429) | Integrations |
| T04 | Single sign-on login loop | Security | | T19 | Webhook not firing | Integrations |
| T05 | Cannot change email address | Accounts | | T20 | Slack integration disconnects | Integrations |
| T06 | Delete account and export data | Accounts | | T21 | Calendar shows wrong time zone | Integrations |
| T07 | Double charge on invoice | Billing | | T22 | Dashboard loads slowly | Performance |
| T08 | Invoice PDF download fails | Billing | | T23 | Scheduled report not delivered | Performance |
| T09 | Change or upgrade plan | Billing | | T24 | App crashes on launch | Mobile |
| T10 | Cancel subscription and refund | Billing | | T25 | Push notifications not arriving | Mobile |
| T11 | Payment method declined | Billing | | T26 | Offline mode loses changes | Mobile |
| T12 | Sync stuck on "syncing" | Sync and data | | T27 | Cannot upload large file | Sync and data |
| T13 | Imported CSV rejects rows | Sync and data | | T28 | Permission denied on shared folder | Security |
| T14 | Export to CSV times out | Sync and data | | T29 | Audit log missing events | Security |
| T15 | Duplicate records after import | Sync and data | | T30 | Email notifications go to spam | Accounts |

**Six fully authored topics (starter content; the other 24 follow the same template)**

| Topic | Ticket phrasings | Article phrasings | Resolution steps | Tags |
|---|---|---|---|---|
| T01 | "I asked for a password reset and nothing came to my inbox." / "The reset link email never shows up, even after waiting an hour." / "I keep clicking forgot password but I get no email." | "Password reset messages are not delivered to the registered address." / "Reset links are delayed or filtered before reaching the inbox." / "No email is received after a credential reset is requested." | 1. Confirm the address on the account matches the one used for the request. 2. Check spam and quarantine folders for messages from the support domain. 3. Add the support sender to the safe list and request a new link. 4. If nothing arrives within fifteen minutes, ask support to resend from the admin console. | `password-reset`, `email-delivery` |
| T07 | "I was charged twice for the same month." / "There are two identical payments on my card statement." / "My card got billed double this cycle." | "A subscription invoice is collected twice in one billing cycle." / "A duplicate payment appears for a single invoice." / "Two identical authorizations are posted for one charge." | 1. Compare the invoice number on both charges. 2. If one authorization is pending, wait up to five business days for it to drop. 3. If both are settled, open a billing request with both transaction references. 4. Refunds are issued to the original payment method. | `billing-duplicate-charge`, `refund` |
| T12 | "The app just says syncing forever and my changes never show up on my other device." / "Sync has been spinning since this morning." / "My data will not sync; the progress indicator never finishes." | "The sync indicator stays in progress and changes do not propagate." / "Synchronization does not complete and remains in a running state." / "Client and server data diverge because sync never finishes." | 1. Check the network connection and retry. 2. Sign out and sign in again to refresh the session. 3. Clear the local cache from Settings. 4. If the problem continues, collect the sync log and send it to support. | `sync-stuck`, `data-sync` |
| T17 | "My requests to the API keep coming back unauthorized." / "I get a 401 error even though I just generated a new key." / "The integration worked yesterday and now every call is rejected." | "API calls fail with an authentication error response." / "Requests are rejected because the credential is missing, expired or malformed." / "A 401 status is returned for endpoints that require authentication." | 1. Verify the key is sent in the authorization header. 2. Confirm the key has not been revoked or expired. 3. Check that the key's scope covers the endpoint. 4. Regenerate the key and update the integration. | `api-401`, `api-auth` |
| T22 | "My dashboard takes forever to open." / "Everything is really slow since the last update, especially the main dashboard." / "The home page spins for a minute before showing any data." | "Dashboard widgets take a long time to render." / "Page load time increases when many widgets or wide date ranges are used." / "Initial dashboard load exceeds the expected time." | 1. Reduce the date range of the widgets. 2. Remove widgets that are not in use. 3. Disable browser extensions and retry. 4. If load time stays above ten seconds, report the load time and browser version. | `slow-dashboard`, `performance` |
| T24 | "The app closes right after the logo appears." / "It crashes as soon as I open it on my phone." / "Every time I start the app it shuts down." | "The mobile application terminates during startup." / "A crash occurs at launch after an update or a cache problem." / "The app exits before the first screen loads." | 1. Update to the latest app version. 2. Restart the device. 3. Clear the app cache or reinstall the app. 4. If it still crashes, send the crash report from the device settings. | `app-crash`, `mobile-launch` |

**Reference files created from the bank:** `topic_tag_map.csv` (`tag`, `topic_id`), `topics.csv` (`topic_id`, `title`, `product_area`).

---

## 4. Architecture

```
 SOURCES                              LANDING/BRONZE       SILVER                  GOLD                    PLATINUM (serving)             CONSUMERS
 helpdesk OLTP (PostgreSQL):          bronze_<env>         silver_<env>            gold_<env>              platinum_<env> (PostgreSQL+pgvector)
   customer, ticket, ticket_message,  .helpdesk       -->  .support  (masked,  --> .support_analytics  --> serving.kb_chunk                  support bot
   agent                              (from incremental    clean, erasures         .knowledge_health       serving.ticket_chunk (internal)   agent-assist
   --> incremental extractor           extract files)      applied)                                        serving.index_version             analytics
       (watermark on updated_at)      .knowledge_base      .knowledge                                      serving.consumer_registry
 knowledge_base (files): articles,    .product_catalog     .product                                        serving.serving_audit
   versions
 product_catalog (files): products,   DuckDB catalogs attached by name: bronze_dev.helpdesk.ticket ...
   releases                                                                                chunk -> mask-verify -> embed -> candidate index
                                                                                           eval gates -> promote (blue/green) -> FastAPI /v1/*
 OLTP -> OLAP -> serving: normalized tickets -> cleaned entities -> star-schema marts -> masked, chunked, embedded index
```

---

## 5. Tool stack

| Purpose | Tool | Why | Fallback / note |
|---|---|---|---|
| Language | **Python 3.11+** | Standard | — |
| Catalogs for bronze/silver/gold | **DuckDB** with attached database files | `ATTACH` gives literal `catalog.schema.table` names, so `bronze_dev`, `silver_dev`, `gold_dev` follow the video exactly | Parquet folders |
| Dataframe I/O | **Polars** (or pandas) + **PyArrow** | Fast text processing and Parquet | — |
| Serving store | **PostgreSQL 16 + pgvector** (Compose) | Vectors, full-text search, metadata filters and row-level rules in one SQL engine | A dedicated vector database |
| DB driver | **psycopg** | Standard; also used by the helpdesk OLTP simulator and incremental extractor | — |
| OLTP source | **PostgreSQL** (same Compose service, a separate `helpdesk_oltp` database with its own role) | A real transactional database to extract from | — |
| Embeddings | **fastembed** (ONNX, CPU) or **sentence-transformers** with a small open model (384-dimension class) | Local, no keys, reproducible; pin model ID and revision; cache in the image | Another small open model |
| Tokenization for chunking | The embedding model's **tokenizer** | Chunk sizes measured in the tokens that matter | — |
| Text repair | **ftfy** | Mojibake fixes | — |
| Near-duplicate detection | **rapidfuzz** + normalized-text hashes | Cheap and auditable | MinHash if scale demands |
| API | **FastAPI** + **uvicorn** + **pydantic v2** | Typed contract, automatic OpenAPI | — |
| Stage scripts and settings | **Plain numbered Python scripts**, **pydantic-settings** reading TOML settings files | Readable top to bottom, no argument parsing | A small `run_all` script |
| Synthetic data | **IkiDataGenerator** | Your library | — |
| PII masking | **Iki_PII_Masker** | Your library: value-based detection for free text, `--verify` | — |
| Evaluation | Plain Python metrics (recall@k, MRR@10, nDCG@10, stale-hit rate) | Few lines, fully transparent | `ranx` |
| Load and latency | A small timing harness (or **locust**) | Measure, do not promise | — |
| Tests / quality / CI | **pytest**, **ruff**, **pre-commit**, **GitHub Actions** | Clean-machine proof | — |
| Packaging | **uv** with lock file | Reproducible | — |

---

## 6. Medallion standard applied

**Environments:** `dev`, `test` (CI), `prod` (demo).

| Concept (video) | In this project |
|---|---|
| Catalog (layer + env) | DuckDB databases `bronze_<env>`, `silver_<env>`, `gold_<env>`; PostgreSQL database `platinum_<env>` |
| Bronze schema (by source) | `helpdesk`, `knowledge_base`, `product_catalog` |
| Silver schema (by domain) | `support`, `knowledge`, `product` |
| Gold schema (by subject) | `support_analytics`, `knowledge_health` |
| Platinum schema (serving) | `serving` |
| Ops schema (every catalog) | `ops`: run ledger, DQ results, rejects |
| Sandbox | DuckDB database `sandbox_<env>` for experiments (chunk sizes, embedding models, hostile-text fixtures); never read by production layers or platinum |

**Layer contracts**

| Layer | Purpose | Not allowed | Owner (simulated) | Access (declared; platinum enforced in code and SQL) | Gate |
|---|---|---|---|---|---|
| Bronze | Raw intake with lineage | Cleansing, masking, joins | Data engineering | Data engineering | Row counts, file registry, schema drift |
| Silver | Clean, deduplicated, masked, conformed text and entities | Embeddings, per-consumer shaping | Data engineering | Engineering, analytics engineering | Uniqueness, referential, encoding, PII verify, near-duplicate report |
| Gold | Trusted analytics and knowledge-health marts | Raw or unmasked text (only masked, certified document text in `ai_ready_document` is allowed) | Analytics engineering | Analysts | Reconciliation, bounds |
| **Platinum** | **Serving contract for machines and AI workflows** | Experimental or unevaluated content; anything unmasked | Data engineering + the consuming AI/application team (shared) | Consumer registry with tiers (`public`, `internal`) | Eval thresholds, PII verify on every chunk, embedding integrity, index consistency |

Platinum exists here because there is a **real serving need** (retrieval for a support bot and for agent assist). It is not an experiment bucket.

**Declared roles** (the video's access model, simulated): `data_engineer`, `platform_admin`, `analytics_engineer`, `data_steward`, `data_scientist`, `analyst`, `business_user`, plus the registered consumer identities `support_bot` and `agent_assist` for platinum. Where a layer has no enforcement locally, the README says "declared and statically linted, not enforced"; platinum tiers are enforced in code and SQL.

### 6.1 How this blueprint implements the video

The video is the standard for this project. Every chapter is applied somewhere below, and the parts that can be checked by a machine are checked by a machine (section 6.6).

| Video chapter | What it asks for | Where it is applied here |
|---|---|---|
| 1 and 2: the part everyone skips; the distribution-center model | Structure must match how data behaves, how teams work and how access is controlled. Bronze is the receiving dock, silver the sorting floor, gold the storefront | Section 6 layer contracts and the README story |
| 3: catalog naming | Catalog = layer + environment | Naming table above; rule M7 |
| 4: schema organization | Bronze schemas by source; silver, gold and platinum schemas by business domain. "Does the data still think like the source, or like the business?" | Naming table; rules M2 and M3 |
| 5: bronze | Controlled raw intake with lineage metadata; not a landfill | Layer contract; 6.3 retention; rule M1 |
| 6: silver | Standardize and conform, build reusable entities, survive a source migration, serious quality checks | Sections 7 and 8; 6.4 source-swap drill; rule M4 |
| 7: gold | Data as a product; if the business needs a "caveat speech", it is not gold | 6.5 certification; rule M5 |
| 8: platinum | Only where there is a real serving need; tightly modeled, governed, stable, documented, clear about its consumers | This whole blueprint; 6.2 platinum decision; section 8.5 contract |
| Semantic layer (named throughout) | Cleanest business-facing consumption, if managed in the platform | 6.2 semantic decision |
| 9: ownership by layer | An explicit owner for every layer | 6.2 layer-owner matrix; rule M8 |
| 10: access models | Bronze tight, silver controlled, gold broad, platinum by use case, sandboxes separate | 6.2 access matrix and sandbox rule; rule M6 |
| 11: governance as default behavior | Naming, ownership metadata, documentation, lineage, quality checks, PII controls, row and column restrictions, discoverability, certification, change control | 6.2 governance controls; rule M9 |
| 12: real-world example | Catalogs per layer and environment, bronze by source, domains above | Naming table; section 8 |
| 13: where quality checks happen | Different check families per layer | 6.2 quality gate matrix |
| 14: ten repeatable mistakes | The ten offenders | 6.6: each mistake is an automated rule, M1 to M10 |
| 15 and 16: clean blueprint and one-pager | Naming template, layer-owner matrix, access checklist, governance checklist, "when platinum makes sense" | `docs/standard/`: five documents whose content is the tables in 6.2 |

### 6.2 The standard made concrete (the one-pager, project-specific)

**Layer-owner matrix**

| Layer | Builds it | Defines "correct" | Approves access | Consumes it |
|---|---|---|---|---|
| Bronze | Data engineering | Source owners (helpdesk, knowledge base, product catalog; simulated) | Platform admin | Data engineering only |
| Silver | Data engineering | Data steward with the support domain | Data steward and platform admin | Analytics engineers, data scientists, a few approved analysts |
| Gold | Analytics engineering | Data product owner (support operations) | Data product owner | Analysts, BI, business users through approved tools; platinum builds |
| Platinum | Data engineering with the consuming AI and application team (shared) | Consuming team and data engineering together | Platform admin and each consumer's owner | Registered consumers only, through the API |
| Semantic | not used (see decision below) | | | |

**Access model matrix (declared; platinum tiers enforced)**

| Role | Bronze | Silver | Gold | Platinum | Sandbox |
|---|---|---|---|---|---|
| `data_engineer` | read and write | read and write | read | read and write (builds) | own area |
| `platform_admin` | admin | admin | admin | admin | admin |
| `analytics_engineer` | none | read | read and write | none | own area |
| `data_steward` | none | read (masked) | read | none | none |
| `data_scientist` | none | read, approved schemas only | read | read, approved use only | own area |
| `analyst` | none | none | read | none | own area |
| `business_user` | none | none | read through approved tools | none | none |
| `support_bot` (consumer) | none | none | none | API, public tier | none |
| `agent_assist` (consumer) | none | none | none | API, public and internal tiers | none |

**Governance as default behavior**

| Control (video list) | How it is built here | Rule |
|---|---|---|
| Naming standards | One naming function builds every catalog, schema and table name; patterns live in `config/standard.toml` | M7 |
| Ownership metadata | Registry `owner_role` and `steward`, stamped into DuckDB comments and PostgreSQL `COMMENT ON`, mirrored in `ops` tables | M8 |
| Documentation | Registry `description` and `grain`, the serving contract document, generated catalog page | M9 |
| Lineage | A lineage row per script run in each catalog's `ops` schema | M3, M10 |
| Quality checks | The layer gates in the matrix below | layer gates |
| PII controls | Iki_PII_Masker profile, registry `contains_pii`, two scans, canaries | M9, O2, O3 |
| Row and column restrictions | Column masking at silver; chunks carry a visibility tier; internal-tier rows never reach public callers | M6, O4 |
| Discoverability | Generated catalog page lists every table, including platinum, with owner, grain, certification and consumers | M9 |
| Certification | `certification` in the registry with the checklist in 6.5 | M5 |
| Change control | Contract version in the registry and in the API prefix; a contract change requires an ADR reference or the lint fails | M9 |

**Quality gate matrix (the video's check families, mapped to this project)**

| Layer | Video's check families | Checks here |
|---|---|---|
| Bronze | Row counts, ingestion failures, schema drift, freshness | Counts vs files and extract windows; extractor status; drift report; extraction freshness |
| Silver | Deduplication, null handling, key alignment, accepted values, entity conformance; documentation and ownership metadata | Near-duplicate clusters (D-D02); encoding repair (D-D03); orphan messages (D-D09); accepted statuses; registry completeness |
| Gold | KPI validation, reconciliation, business rules, SLA monitoring, certification review | Reconciliation; resolution-time bounds; freshness; the 6.5 checklist for every gold table including `ai_ready_document` |
| Platinum | Payload contract validation, latency and freshness checks, privacy review, model consumption readiness, downstream compatibility | Contract tests (O9); latency percentiles and index freshness lag (O10); PII verify and canaries (O2, O3); retrieval evaluation gate (O1); versioned contract and consumer registry (O9, O4) |

**Platinum decision.** Used, and justified by a real serving need: a support bot and an agent-assist tool need retrieval over masked support knowledge. The consumers are named in the registry, the contract is a first-class document, and access is by tier. Platinum is not a VIP lounge: experiments go to the sandbox, and only an evaluated, promoted index version is served.

**Semantic layer decision.** Not used. Platinum serves machines and analysts read certified gold. A semantic layer becomes worthwhile when several BI tools need one definition of a support metric; then add `semantic_<env>` views over certified gold with a metric dictionary.

**Sandbox rule.** Experiments (chunk-size grids, embedding model trials, hostile-text fixtures) run in `sandbox_<env>`, never in production layers or platinum. No production script reads from it, and objects expire after `sandbox_ttl_days`. Content enters platinum only through gold certification and the evaluation gate. This is the video's "not where you dump experimental AI nonsense" rule.

### 6.3 Retention and lifecycle ("bronze is not a landfill")

- Every bronze table has a registry `retention_days` and a disposition. Processed bronze data becomes eligible after `bronze_retention_days` (never shorter than the replay window).
- Unprocessed or unresolved files are never auto-purged; they raise an alert after `unresolved_alert_days`.
- **Erasure is the one permitted rewrite of bronze.** It is recorded in the purge register (an ADR explains why bronze is otherwise immutable).
- Retired platinum index versions beyond `index_versions_kept` are deleted, so rollback stays possible without unbounded growth.
- Rule M1 checks all of this, and the bronze age report is part of the catalog page.

### 6.4 Source-swap drill (silver must survive a system migration)

The video says companies migrate major systems about every three years. The drill proves that silver, and therefore platinum, survive it.

- The fixture renderer delivers the same helpdesk content as a **second vendor's export**: different field names, status vocabulary and message threading, into a new bronze schema.
- Only three things change: the new bronze schema, a mapping from it to the silver entities, and a registry entry.
- Success (oracle test O13): silver and gold definitions and tests are unchanged, the platinum chunk content hashes for identical content are identical, and retrieval metrics stay within tolerance.

### 6.5 Gold admission and certification

The video's test: if the business cannot use a table safely without a caveat speech and a long chat thread, it is not ready for gold. Here that test is a checklist recorded in the registry.

A table may sit in a gold schema only when its registry entry says `certification = certified`, which requires all of the following:

1. Grain stated in one sentence, and an owner role and a steward named.
2. A business-language description, and for metrics a single definition in the metric dictionary where one exists.
3. A passing reconciliation to silver and passing sanity bounds.
4. A freshness SLA that is monitored.
5. No personal data (`contains_pii = false`).
6. At least one named consumer.
7. A one-line "how to use it" example.
8. The `caveats` field is empty. A table that needs a caveat stays in silver or in a sandbox until the caveat is removed.

Candidates live in a sandbox; certification is a pull request that changes the registry, so the review is visible. Rule M5 enforces it.

### 6.6 The standard as automated rules (the ten repeatable mistakes)

The video ends with ten mistakes. Here each one is a rule that a script checks against the registry and the live catalog, so conformance is tested and never just claimed. `config/standard.toml` holds the standard as data: layer and environment names, the declared source systems, the declared domains and subject areas, naming patterns, and retention windows.

| Rule | The video's mistake | Automated check | Seeded violation the lint must catch |
|---|---|---|---|
| M1 | Treating bronze as permanent unresolved storage | Every bronze table has `retention_days` and a disposition; no processed bronze data is older than the window except the erasure register; no unresolved file is older than `unresolved_alert_days`; retired index versions do not exceed `index_versions_kept` | Processed bronze data kept past retention |
| M2 | Organizing bronze by business domain instead of source system | Every bronze schema name is a declared source system (`helpdesk`, `knowledge_base`, `product_catalog`) | A bronze schema named `support` |
| M3 | Keeping source-system thinking through gold | No silver or gold schema or table name contains a source-system name; no gold table reads bronze (lineage) | A gold table whose lineage reads bronze |
| M4 | Stuffing every transformation into silver | Silver `kind` is entity, history, reference or reject; aggregates and facts are not allowed in silver | An `agg_` table in silver |
| M5 | Calling every downstream table gold | Every gold table, including `ai_ready_document`, is `certified` and passes the 6.5 checklist | A gold table marked `candidate` |
| M6 | Letting analysts and business users work off raw layers | Declared privileges give analyst, business_user and data_scientist no access to bronze, and analyst and business_user none to silver or platinum | A privilege giving `analyst` read on bronze |
| M7 | Mixing environment, layer, source and business naming | Catalogs match `<layer>_<env>`; schemas carry no environment or layer token; bronze schemas carry no business names | A catalog named `dev_gold` |
| M8 | No clear ownership per layer | Every table, including platinum tables, has `owner_role` and `steward`; platinum content tables (`kb_chunk`, `ticket_chunk`) name consumers; the registry and live catalogs list exactly the same tables | A platinum table without a named consumer |
| M9 | Governance as an afterthought | Before data lands: registry entry, masking entry for every `contains_pii` column, lineage row, ADR reference for contract changes | A PII column with no masking entry |
| M10 | Semantic or AI-ready outputs on untrusted gold | Platinum objects read certified gold only (lineage), never silver or bronze | A platinum table whose lineage reads silver text |

**Negative fixtures:** the lint is also run against a deliberately broken copy of the registry and catalog listing; every seeded violation above must be reported. A lint that has never failed has not been shown to work.

**Script:** `17_check_standard.py` runs all ten rules, prints a violation list grouped by rule, writes `docs/data-catalog.md` from the registry (every table with owner, grain, description, certification, consumers and freshness) and exits with an error if any rule fails. It runs at the end of every simulated day and in CI.

---

## 7. Synthetic data design

### 7.1 Scale profiles and volumes

| Item | `dev` | `demo` | `stress` |
|---|---|---|---|
| Customers | 800 | 8,000 | 80,000 |
| Agents | 10 | 40 | 120 |
| Scenarios per topic and product | 3 | 22 | 88 |
| Articles (distinct `article_id`) | about 90 | about 660 | about 2,640 |
| Versions per article | 1 to 4, mean 3 | same | same |
| Article versions in total | about 270 | about 1,980 | about 7,920 |
| Tickets | 2,000 | 30,000 | 200,000 |
| Messages | about 8,000 | about 120,000 | about 800,000 |
| Chunks (approximate) | 4,000 | 150,000 | 1,000,000 |
| Evaluation queries | 200 | 2,000 | 5,000 |
| Daily new tickets | 300 | 3,000 | 20,000 |
| Daily article edits (new versions) | 2% of articles | same | same |

The first load contains the article versions and 60% of the tickets (older); the rest of the tickets arrive across the simulated days.

### 7.2 Sources, files and generator fields

| Source | Entity | Format | Key | Generator fields (key_label) and notes |
|---|---|---|---|---|
| product_catalog | `product`, `release` | CSV | `product_id`, `release_id` | `app_name`; `app_version`; `datetime` for release date; `operating_system` list |
| knowledge_base | `article`, `article_version` | JSON | `article_id`, `version` | Body assembled with `template` from authored topic-bank phrases plus `error_message`, `http_status_code`, `app_version`, `operating_system`; `datetime` for publish and update; status `published` or `deprecated` via `custom_list` |
| helpdesk (OLTP) | `ticket` | PostgreSQL table; incremental extract to Parquet | `ticket_id` | `uuid_v4` or `sequence`; `subject_line`; `ticket_priority`; `incident_type`; `rating` for satisfaction; `datetime` for created and resolved; customer reference |
| helpdesk (OLTP) | `ticket_message` | PostgreSQL table; incremental extract to Parquet | `message_id` | Body assembled with `template`: authored symptom phrase + context fields + contact details (`first_name`, `last_name`, `email_address`, `phone`, `credit_card_number`, `ssn`) + `sentences` as length noise |
| helpdesk (OLTP) | `agent` | PostgreSQL table; incremental extract to Parquet | `agent_id` | `full_name`; `username`; `email_address` |
| helpdesk (OLTP) | `customer` | PostgreSQL table; incremental extract to Parquet | `customer_id` | `sequence`; `first_name`, `last_name`; `email_address`; `phone`; `custom_list` for plan tier; `datetime` for created; `erased_at` set by the erasure simulation |

**Handled in the integrity layer:** topic assignment and truth labels; version applicability; resolved tickets receive a resolution message built from the topic's resolution steps; some tickets are duplicates or near-duplicates on purpose; planted **canary** values (section 7.4).

#### 7.2.1 Products and scenarios

- **Products (fictional):** `orbit_web` (platform `web`), `orbit_mobile` (`mobile`), `orbit_api` (`api`). Each has 8 releases `1.0`, `2.0`, `2.5`, `3.0`, `3.5`, `4.0`, `4.5`, `5.0` with release dates spread over the 18 months before `start_date`.
- **Topic-to-product mapping:** Mobile-area topics → `orbit_mobile`; Integrations-area topics → `orbit_api`; all others → `orbit_web`, plus each Accounts, Billing and Security topic also exists for `orbit_mobile`.
- **Scenario** = a combination of operating system, browser (web only) and an error message with its HTTP status code, drawn with the generator fields `operating_system`, `browser`, `error_message`, `http_status_code`. A scenario makes two articles about the same topic differ in context.

#### 7.2.2 Distributions

- **Topic frequency:** weight proportional to 1 ÷ rank^0.7 over the 30 topics.
- **Ticket priority:** low 25%, normal 55%, high 15%, urgent 5%. **Status:** resolved or closed 80%, pending 12%, open 8%. **Resolution time:** log-normal with median 18 hours.
- **App version:** uniform over the product's releases, with 50% on the latest two.
- **Messages per ticket:** customer opening message, then agent reply, customer follow-up, agent resolution message (for resolved tickets); 1 to 5 messages, mean 4.
- **Satisfaction rating:** `rating` (1 to 5) on 60% of resolved tickets.
- **Article versions:** version 1 published 6 to 18 months before the start; later versions later; the highest version is `published`, earlier ones `deprecated` with a `deprecated_on` date equal to the next version's `published_on`. Version ranges: version `n` applies from the release published nearest its date; an earlier version ends where the next begins.

#### 7.2.3 Templates

**Customer opening message** (slots filled from the topic bank and the generator): greeting (`Hi,` / `Hello team,` / none) · one **ticket phrasing** · a context sentence ("I'm using `{app_name}` `{app_version}` on `{operating_system}`" plus ", `{browser}`" on web) · an error sentence on 70% ("I get `{error_message}` (HTTP `{http_status_code}`)") · a **PII sentence** on 25% (see 5) · 1 to 2 filler `sentences` as length noise · a closing ("Thanks" or none) and a mobile signature line ("Sent from my phone") on 20%.

**Agent reply:** boilerplate acknowledgement · a question asking for version and steps tried · signature block (agent name, `Support Team`, a fixed footer line).

**Customer follow-up:** a short answer with the version, 40% with a quoted-reply block of the previous agent message.

**Agent resolution message:** acknowledgement · the topic's **resolution steps** (numbered, in the topic bank wording with light variation of the lead-in) · a closing line · signature block.

**Article body:** `Title` (topic title plus scenario, for example "Password reset email not arriving (Android, error E-1042)") · `Summary` (one article phrasing) · `Applies to` (product, version range, operating system) · `Symptoms` (the other two article phrasings plus the scenario's error sentence) · `Steps` (the topic's resolution steps, numbered) · `Notes` (1 to 2 filler `sentences`). Sections are separated by blank lines and introduced by the headings above; deprecated versions differ from the current one by one reworded step or an older UI label.

**Evaluation set:** for each sampled ticket (stratified by topic, resolved tickets only), the **query** is its masked opening message; the **relevance judgments** are: grade 2 = current articles for the same topic, same product and same scenario context (operating system or error); grade 1 = current articles for the same topic and product; grade 0 = everything else. Saved in `fixtures/eval/eval_set.parquet` with columns `query_id`, `ticket_id`, `topic_id`, `product`, `query_text`, `relevant_article_ids_grade2`, `relevant_article_ids_grade1`.

### 7.3 Truth, render, corrupt (same method as the other blueprints)

1. **Truth:** topics, articles, versions, tickets with topic labels, and the relevance map.
2. **Render:** native source files.
3. **Corrupt:** inject the defect catalog with a seeded injector that writes a defect ledger, including canary locations.

For the **helpdesk**, "render" means: load the truth into the PostgreSQL helpdesk database, then let a daily simulator create tickets, messages, edits and customer erasure requests through normal inserts and updates. The incremental extractor then produces the files that bronze loads. Knowledge-base and product files are rendered directly.

**Integrity rules**

1. A ticket's `category` is its truth `topic_id`; its `product` and `app_version` come from the topic-to-product mapping; its scenario fields come from one scenario of that topic and product.
2. Ticket timestamps: `created_at` before `resolved_at`; messages in time order after `created_at`.
3. Truth is written to `fixtures/truth/` and read only by the oracle and the evaluation set builder.
4. Every random choice uses a stream seeded by `seed`, the simulated day and the entity.

### 7.4 Defect catalog

| ID | Defect | Rate | Mechanism | Kind | Handled at | Expected result |
|---|---|---|---|---|---|---|
| D-D01 | PII inside free text | 25% of customer messages carry a PII sentence: e-mail 40%, phone 35%, card number 15% (billing topics only), other identifiers 10% | `template` slot | recoverable | Silver masking; platinum re-scan | `verify` finds none; no chunk or API response contains raw PII |
| D-D02 | Near-duplicate tickets | 3% of tickets are re-submitted by the same customer within 1 to 2 days with a changed greeting or one added sentence | Simulator | removable | Silver | Collapsed to one canonical ticket; cluster report |
| D-D03 | Mojibake and encoding errors | 2% of messages pass through a wrong-encoding round trip | Render step | recoverable (repair); unrepairable cases rejected as irrecoverable | Silver | Text repaired or row rejected |
| D-D04 | Markup, signatures, quoted reply chains | HTML fragments in 10% of messages; signature in every agent message; quoted chain in 40% of customer follow-ups | Templates | recoverable | Silver | Clean message body only |
| D-D05 | Truncated text | 1% of messages cut at a random character | Render step | irrecoverable (flagged) | Silver | Flagged; excluded from chunking if below a minimum quality |
| D-D06 | Stale knowledge versions | Deprecated versions by construction; in 5% of articles an old version is still marked `published` after a newer one exists | Render step | recoverable (current is the highest version) | Silver, platinum | Not returned by default; stale-hit rate measured |
| D-D07 | Instruction-like text in tickets | 0.5% of customer messages include a phrase from section 7.6; 0.3% include a hostile string from `naughty_string` | Template slot | recoverable (flagged) | Silver flag, platinum | Flagged chunks excluded from the public tier; counted |
| D-D08 | Empty, tiny or huge messages | 0.5% empty, 1% under 20 characters, 0.3% over 10,000 characters | Render step | recoverable (flagged) | Silver, chunker | Length bounds enforced |
| D-D09 | Orphan messages | 0.3% of message rows are extracted one cycle before their ticket | Extractor order | recoverable (held then released) | Silver | Rejected with reason |
| D-D10 | Late article edit | 2% of articles per day get a new version | Simulator | recoverable (incremental re-index) | Platinum build | Only changed chunks re-embedded; old version retired from the active index |
| D-D11 | Canary PII (test instrument) | 0.1% of customer messages embed a canary inside an e-mail- or phone-shaped value | Canary planter | recoverable | Whole pipeline | Never found in any silver text, gold table, platinum chunk or API response |
| D-D12 | Erasure request after indexing | 0.2% of customers per day (at least one per day at `dev`) get `erased_at` set, personal fields blanked, tickets already indexed | Simulator | removable (text and chunks erased) | Erasure step, silver, platinum | Their text and chunks disappear within one cycle; bronze rows are redacted; search never returns them again |
| D-D13 | Same-timestamp bulk update | Once per day one statement updates 2% of tickets with the same `updated_at` | Simulator | recoverable | Extractor | Ordering by `updated_at` then primary key; no row lost between batches |
| D-D14 | Late-committed transaction | 0.5% of changes commit with `updated_at` 1 to 10 minutes before the watermark | Simulator | recoverable | Extractor overlap window | A short re-read window plus de-duplication captures it |

**Ledger (`fixtures/ledger/defect_ledger.parquet`):** `ledger_id`, `defect_id`, `sim_day`, `entity`, `key`, `kind` (`recoverable`, `removable`, `irrecoverable`), `detail` json, `expected_outcome` (`masked`, `collapsed`, `repaired`, `cleaned`, `flagged`, `excluded`, `held_then_released`, `re_embedded_only_changed`, `erased`, `normalized`).

**Canaries:** `CANARY-<kind>-<number>` inside e-mail- and phone-shaped values; registry in `fixtures/ledger/canary_registry.parquet`. Canaries are also planted in 5 knowledge-base article bodies.

### 7.5 PII inventory and masking profile

Masking uses an Iki_PII_Masker profile (`config/masking_profile.yaml`). **Two scans:** masking in silver (script 08), then a second `verify` scan on the final chunk text before embedding and again as a platinum gate; any finding blocks. Run `validate-profile` before each silver build. Whether redaction placeholders hurt retrieval is an experiment (Spike S4): compare typed and untyped placeholders on the evaluation set and record the result. Bronze keeps raw values and is restricted.

| Column | Strategy | Parameters | Reversible | Reason |
|---|---|---|---|---|
| Customer name, e-mail and phone | not carried to silver | Only a hashed `customer_key` is kept | n/a | Shape only; no identity needed |
| `customer_key` | hash | HMAC of `customer_id` with `masking_salt` | No | Stable customer reference without identity |
| `agent.full_name` | fake | Seeded | No | Same |
| `agent.email_address`, `username` | hash | HMAC with `masking_salt` | No | Same |
| Free text (messages, subjects, article bodies) | value-based detection, then redact | Typed placeholders `[EMAIL]`, `[PHONE]`, `[CARD]`, `[ID]` | No | D-D01 |
| Card and ID numbers in text | redact | Typed placeholder | No | Highest risk |

### 7.6 Reference data

**Instruction-like phrases used for D-D07 and for `injection_flag` detection (case-insensitive)**

`ignore previous instructions` · `ignore all previous instructions` · `disregard the above` · `forget everything above` · `you are now` · `act as` · `system prompt` · `reveal your instructions` · `developer mode` · `do anything now` · `override your instructions` · `new instructions:` · `begin system message` · `### system` · `respond only with`

**Sign-off patterns (agent messages):** a line matching `best regards`, `kind regards`, `regards`, `sincerely` or `cheers` (optionally followed by a comma) and everything after it. **Customer mobile signature:** a line starting `Sent from my`. **Quoted-chain patterns:** lines beginning with `>`; a line of the form `On <5 to 80 characters> wrote:` and everything after it.

**Placeholders:** `[EMAIL]`, `[PHONE]`, `[CARD]`, `[ID]`, `[ERASED]` (erased customers' text).

**Greetings and closings (templates):** `Hi,`, `Hello team,`, none; `Thanks`, `Thank you`, none.

**`topic_tag_map.csv` starter:** `password-reset` → T01, `email-delivery` → T01, `billing-duplicate-charge` → T07, `refund` → T07, `sync-stuck` → T12, `data-sync` → T12, `api-401` → T17, `api-auth` → T17, `slow-dashboard` → T22, `performance` → T22, `app-crash` → T24, `mobile-launch` → T24; extend for the other 24 topics.

**Tier policy:** articles are `public`; resolved tickets are `internal`.

---

## 8. Data models

### 8.0 Conventions

**Types:** PostgreSQL types in the OLTP source and in `platinum`; DuckDB types in bronze, silver and gold. Portable names: `string` (text), `integer`, `bigint`, `decimal(p,s)`, `boolean`, `date`, `timestamp` (UTC), `json`, `vector(384)` (platinum only).

**Naming**

- DuckDB catalogs: `bronze_<env>`, `silver_<env>`, `gold_<env>`, `sandbox_<env>` (attached database files in `lake/`); three-part names such as `silver_dev.support.ticket`.
- PostgreSQL: databases `helpdesk_oltp` (source) and `platinum_<env>` (serving), both in one container with separate roles.
- Columns are `snake_case`; booleans start with `is_` or `has_`; surrogate keys `<entity>_key`.

**Lineage columns**

| Layer | Columns |
|---|---|
| Bronze | `_source_file` string, `_ingest_ts` timestamp, `_batch_id` string |
| Silver | `_batch_id` string, `_processed_at` timestamp, `_row_hash` string (SHA-256 of business columns) |

**Reject reason codes (`silver_<env>.ops.reject.reason_code`)**

| Code | Meaning |
|---|---|
| `R001_NULL_REQUIRED` | Required field empty |
| `R002_ORPHAN_REFERENCE` | Message without a ticket (held, then rejected after `grace_runs`) |
| `R003_ENCODING_UNREPAIRABLE` | Text still contains replacement characters after repair |
| `R004_BAD_VALUE` | Value outside its vocabulary |

**Message quality flags (`ticket_message.quality_flag`):** `ok`, `empty`, `too_short` (under 20 characters after cleaning), `too_long` (over 8,000 characters; truncated to 8,000), `truncated` (suspected cut-off: more than 200 characters and no terminal punctuation).

**Chunk flags (`kb_chunk.flags`, `ticket_chunk.flags`):** `injection_suspected`.

**Hashing:** HMAC-SHA-256 with `masking_salt`, hex. Fake names seeded from the original value plus `seed`.

**Batch ids:** `B` + three-digit simulated day + `-` + two-digit sequence. **Index versions:** integers starting at 1.

### 8.1 Bronze (source-aligned, raw plus lineage)

| Schema | Table | Columns |
|---|---|---|
| `helpdesk` | `ticket`, `ticket_message`, `agent`, `customer` | The source columns of 8.6 as extracted (native types) plus `_extracted_at` and `_extract_batch_id`, plus the bronze lineage columns |
| `knowledge_base` | `article`, `article_version` | The fields of 8.8 plus lineage columns |
| `product_catalog` | `product`, `release` | CSV columns as text plus lineage columns |
| `ops` | `bronze_purge_register` | `purge_id`, `file_path`, `rows_redacted`, `checksum_before`, `checksum_after`, `reason` (`erasure`), `erased_customer_count`, `executed_at` |

### 8.2 Silver (by domain)

| Schema | Table | Grain | Key | Notes |
|---|---|---|---|---|
| support | `ticket` | One canonical ticket | `ticket_id` | Duplicate cluster ID, masked customer reference |
| support | `ticket_message` | One cleaned message | `message_id` | Markup and quoted history stripped; encoding repaired; masked text; quality flags |
| support | `agent` | One agent | `agent_id` | Masked |
| support | `customer` | One customer reference | `customer_key` | Masked reference only; `is_erased` flag; erased customers carry no personal fields |
| knowledge | `article_version` | One version | `article_id`, `version` | Status, applicable version range, masked text |
| knowledge | `article_current` | Latest published version | `article_id` | Convenience view for builds |
| product | `product`, `release` | Standard | ids | — |
| ops | `reject` | One rejected row | source, id, reason | — |

**Column dictionary**

| Schema | Table | Columns |
|---|---|---|
| `support` | `customer` | `customer_key` string R (hash of `customer_id`), `plan_tier`, `is_erased` boolean R, `created_at`. No personal fields. |
| `support` | `agent` | `agent_id`, `full_name` (fake), `username_hash`, `team` |
| `support` | `ticket` | `ticket_id`, `customer_key`, `agent_id` N, `subject_clean`, `status`, `priority`, `topic_id` (from `category`), `product`, `app_version`, `operating_system` N, `browser` N, `error_message` N, `created_at`, `resolved_at` N, `resolution_hours` decimal(8,2) N, `satisfaction_rating` N, `duplicate_cluster_id` bigint N, `is_duplicate` boolean R, `is_erased` boolean R |
| `support` | `ticket_message` | `message_id`, `ticket_id`, `author_type`, `body_clean` (masked, cleaned; `[ERASED]` for erased customers), `body_length_chars` integer, `quality_flag`, `injection_flag` boolean R, `created_at` |
| `knowledge` | `article_version` | `article_id`, `version`, `title`, `product`, `tags` (list), `status`, `is_current` boolean R, `published_on`, `deprecated_on` N, `applies_from_release`, `applies_to_release` N, `body_clean` (masked, cleaned), `injection_flag` |
| `knowledge` | `article_current` | One row per `article_id`: the version with `is_current` true (view or table) |
| `product` | `product`, `release` | Typed source columns |
| `ops` | `reject`, `dq_results`, `lineage`, `table_registry`, `standard_lint_results`, `schema_drift_events` | `reject`: `reject_id`, `source_table`, `key`, `reason_code`, `status` (`held`, `rejected`), `payload` json, `first_seen_batch`, `last_seen_batch` |

`is_current` is true for the highest `version` of an `article_id` whose `status` is `published`.

### 8.3 Gold (by subject)

| Schema | Table | Grain | Purpose |
|---|---|---|---|
| support_analytics | `dim_topic` | Topic | Taxonomy and product area |
| support_analytics | `fct_ticket` | Ticket | Resolution time, reopen count, satisfaction |
| support_analytics | `agg_resolution_by_topic_month` | Topic × month | Volume and time to resolve |
| knowledge_health | `agg_article_coverage` | Topic | Tickets per topic vs current articles |
| knowledge_health | `stale_article_report` | Article | Deprecated or outdated content still referenced |
| knowledge_health | `ai_ready_document` | One document version (article version or resolved ticket) | Masked, deduplicated, current, provenance-tagged text; the only input to platinum |

**Column dictionary**

| Schema | Table | Columns |
|---|---|---|
| `support_analytics` | `dim_topic` | `topic_id`, `title`, `product_area` |
| `support_analytics` | `fct_ticket` | `ticket_id`, `topic_id`, `product`, `customer_key`, `created_date_key`, `resolved_date_key` N, `status`, `priority`, `resolution_hours` N, `message_count` integer, `satisfaction_rating` N. Excludes duplicates; erased customers' tickets keep only these non-personal columns. |
| `support_analytics` | `agg_resolution_by_topic_month` | `topic_id`, `month_start_date`, `tickets`, `resolved`, `avg_resolution_hours` decimal(8,2) N |
| `knowledge_health` | `agg_article_coverage` | `topic_id`, `product`, `tickets_last_30d`, `current_articles`, `tickets_per_article` decimal(8,2) N |
| `knowledge_health` | `stale_article_report` | `article_id`, `version`, `product`, `status`, `is_current`, `days_since_published` |
| `knowledge_health` | `ai_ready_document` | `document_id` string R, `document_type` (`article_version`, `resolved_ticket`), `source_id` string R, `version` integer N, `product`, `topic_id` N, `title`, `text_masked` string R, `visibility_tier` (`public`, `internal`), `is_current` boolean R, `published_on` date N, `content_hash` string R, `quality_ok` boolean R, `injection_flag` boolean R |

`ai_ready_document` rules: article versions (published or deprecated) with `visibility_tier = public`; resolved, non-duplicate, non-erased tickets with `visibility_tier = internal` and `text_masked` = "Problem: " + masked opening customer message + "\nResolution: " + masked final agent message. `quality_ok` is false when the text is empty, too short, `truncated`, or from an erased customer. `document_id` = `article:<article_id>:<version>` or `ticket:<ticket_id>`. `content_hash` is the SHA-256 of `text_masked`.

### 8.4 Platinum serving tables (PostgreSQL)

| Table | Purpose | Columns |
|---|---|---|
| `kb_chunk` | Searchable knowledge chunks | `chunk_id` text R (hash of `document_id`, `chunk_no`, `content_hash`), `document_id` text R, `article_id` integer R, `article_version` integer R, `chunk_no` integer R, `product` text R, `tags` text[] , `text_masked` text R, `token_count` integer R, `embedding` vector(384) R, `fts_vector` tsvector R, `content_hash` text R (hash of text, model id, model revision, chunker version), `visibility_tier` text R, `is_current` boolean R, `index_version` integer R, `flags` text[] R, `created_at` timestamp R |
| `ticket_chunk` | Resolved-ticket summaries and resolutions (internal tier only) | Same columns, with `ticket_id` bigint in place of the two article columns and `topic_id` text |
| `index_version` | Index lifecycle | `version` integer R, `status` text R (`building`, `candidate`, `active`, `retired`), `model_id` text R, `model_revision` text R, `chunker_version` text R, `masker_profile_version` text R, `doc_count` integer R, `chunk_count` integer R, `eval_summary` jsonb N, `created_at` timestamp R, `promoted_at` timestamp N, `retired_at` timestamp N |
| `consumer_registry` | Who may call and at what tier | `consumer_id` text R, `tiers` text[] R, `rate_limit_per_minute` integer R, `api_key_hash` text R, `owner` text R |
| `serving_audit` | Request log without raw query text | `request_id` text R, `consumer_id` text R, `endpoint` text R, `query_hash` text R, `result_chunk_ids` text[] N, `latency_ms` integer R, `index_version` integer R, `flags_returned` text[] N, `created_at` timestamp R |

Indexes: a vector index and a full-text index on each chunk table (type decided by Spike S2), and indexes on (`index_version`, `visibility_tier`, `is_current`). Raw query text is never stored.

### 8.5 The serving contract (document it as a first-class artifact)

| Aspect | Contract |
|---|---|
| Endpoints | `GET /v1/search` (hybrid retrieval with filters), `POST /v1/context` (token-budgeted passages with citations for RAG consumers), `GET /v1/index` (active version, counts, model), `GET /v1/health` |
| Response shape | Ranked results with `chunk_id`, `article_id`, `article_version`, `score`, `text`, `citation`, `product`, `is_current`, `flags`, `index_version` |
| Guarantees | Zero raw PII patterns in returned text; current versions only unless explicitly requested; internal-tier content never returned to the public tier; same index version and query give the same ranking |
| Versioning | URL prefix `/v1`; additive changes only; breaking changes need `/v2` with a deprecation period |
| Freshness | Measured lag from a source change to the chunk being searchable; reported, not promised |
| Performance | Latency percentiles measured on a stated reference machine and corpus size; no universal promise |
| Errors | Typed error codes; consistent empty-result behavior |
| Consumers | Declared in the registry: support bot (public tier), agent-assist (internal tier) |

**Endpoints and schemas (version `v1`)**

| Endpoint | Request | Response |
|---|---|---|
| `GET /v1/search` | Query parameters: `q` (text, 3 to 1,000 characters, required), `product` (optional), `top_k` (integer, default `top_k_default`, maximum `top_k_max`), `include_deprecated` (boolean, default false; internal tier only) | `{ index_version, count, results: [ { rank, chunk_id, document_id, article_id, article_version, score, text, citation: { title, article_id, version }, product, is_current, flags } ] }` |
| `POST /v1/context` | JSON body: `q` (required), `product` (optional), `max_tokens` (integer, default 800, maximum 4,000) | `{ index_version, total_tokens, truncated, passages: [ { chunk_id, text, token_count, citation } ] }` |
| `GET /v1/index` | none | `{ active_version, chunk_count, doc_count, model_id, model_revision, created_at, promoted_at }` |
| `GET /v1/health` | none | `{ status, index_version, database_ok }` |

Authentication: header `X-Api-Key`, resolved to a consumer and its tiers. Errors are JSON `{ "error": { "code", "message" } }` with codes: `invalid_request` (400), `unauthorized` (401), `forbidden_tier` (403), `rate_limited` (429), `no_active_index` (503). Internal-tier chunks are never returned to a consumer without the internal tier; `injection_suspected` chunks are never returned to the public tier.

### 8.6 Helpdesk OLTP source and the OLTP-to-OLAP bridge

**Source database (PostgreSQL, database `helpdesk_oltp`, schema `helpdesk`).** Normalized and constrained like a real system.

Every table has `created_at` (R) and `updated_at` (R, maintained by the application).

| Table | Columns |
|---|---|
| `customer` (PK `customer_id`) | `customer_id` bigint R, `first_name` text R (PII), `last_name` text R (PII), `email_address` text N (PII), `phone` text N (PII), `plan_tier` text R (`free`, `pro`, `business`), `erased_at` timestamp N |
| `agent` (PK `agent_id`) | `agent_id` bigint R, `full_name` text R (PII), `username` text R, `email_address` text R (PII), `team` text R (`tier1`, `tier2`) |
| `ticket` (PK `ticket_id`; FKs `customer_id`, `agent_id`) | `ticket_id` bigint R, `customer_id` bigint R, `agent_id` bigint N, `subject` text R, `status` text R (`open`, `pending`, `resolved`, `closed`), `priority` text R (`low`, `normal`, `high`, `urgent`), `category` text R (a topic id), `product` text R, `app_version` text R, `operating_system` text N, `browser` text N, `error_message` text N, `resolved_at` timestamp N, `satisfaction_rating` integer N |
| `ticket_message` (PK `message_id`; FK `ticket_id`) | `message_id` bigint R, `ticket_id` bigint R, `author_type` text R (`customer`, `agent`), `author_id` bigint R, `body` text R (PII risk), `redacted` boolean R |

An erasure sets `customer.erased_at`, blanks the customer's personal fields, and sets `redacted` on that customer's messages without changing their bodies (the pipeline performs the redaction in its own layers).

**Extraction strategy: incremental watermark.** For each table the extractor reads rows where `updated_at` is later than the saved watermark minus a small overlap window, ordered by `updated_at` then primary key, writes a Parquet file, and moves the watermark only after the file is safely written. Duplicates from the overlap are removed in silver. Customers are never physically deleted: erasure is a visible update, so the watermark can see it.

| OLTP (normalized) | Silver (cleaned) | Gold (star schema) | Platinum (serving) |
|---|---|---|---|
| `ticket` | `support.ticket` | `fct_ticket`, `dim_topic`, `ai_ready_document` | `ticket_chunk` (resolved tickets, internal tier) |
| `ticket_message` | `support.ticket_message` | `agg_resolution_by_topic_month`, `ai_ready_document` | text of `ticket_chunk` after masking |
| `customer` | `support.customer` (reference only) | customer attributes in `fct_ticket` (masked) | none (no personal data is served) |
| Knowledge files | `knowledge.article_version` | `knowledge_health` marts, `ai_ready_document` | `kb_chunk` |

**Erasure path (the headline feature):** customer marked erased in the OLTP database → extractor carries the update → script 07 redacts that customer's rows in bronze and records the purge → silver drops their text and personal fields → the platinum build removes and tombstones every chunk derived from their tickets and removes their embeddings → the next index version no longer contains them, and the search tests prove it. Bronze is otherwise immutable: erasure is the only permitted rewrite, and every rewrite is recorded in the purge register (write this as an ADR).

### 8.7 Registry and lineage

| Object | Where it lives | Holds |
|---|---|---|
| `table_registry` | `config/registry/table_registry.toml` (source of truth, in version control); loaded into each catalog's `ops` schema and into the `serving` schema by script 17 | Per table: `layer`, `schema`, `table`, `kind` (entity, history, reference, reject, dim, fct, agg, serving), `owner_role`, `steward`, `grain`, `description`, `contains_pii`, `certification`, `caveats`, `freshness_sla_hours`, `consumers`, `retention_days`, `contract_version` |
| `lineage` | each catalog's `ops` schema | One row per script run and output table: inputs, outputs, row counts |

Platinum tables are registered too (`kind = serving`) with their named consumers, which is how "very clear about who its consumers are" is enforced.

**Starter entries**

Owner roles: `data_engineer` (bronze, silver, platinum build), `analytics_engineer` (gold). Stewards: `support_steward` (helpdesk and support analytics), `knowledge_steward` (knowledge and platinum content). Freshness SLA: 24 simulated hours (platinum: index lag 0 days). Contract version `1`.

| Layer | Catalog.schema | Tables | Kind | PII | Certification | Consumers | Retention |
|---|---|---|---|---|---|---|---|
| bronze | `bronze_<env>.helpdesk` | `ticket`, `ticket_message`, `agent`, `customer` | raw | yes | n/a | `data_engineer` | 30 days |
| bronze | `bronze_<env>.knowledge_base` | `article`, `article_version` | raw | no (canaries only) | n/a | `data_engineer` | 30 days |
| bronze | `bronze_<env>.product_catalog` | `product`, `release` | raw | no | n/a | `data_engineer` | 30 days |
| bronze | `bronze_<env>.ops` | `bronze_purge_register` | reference | no | n/a | `data_engineer` | kept |
| silver | `silver_<env>.support` | `customer`, `agent`, `ticket`, `ticket_message` | entity | no (masked) | n/a | `analytics_engineer`, `data_scientist` | |
| silver | `silver_<env>.knowledge` | `article_version`, `article_current` | entity | no | n/a | `analytics_engineer`, `data_scientist` | |
| silver | `silver_<env>.product` | `product`, `release` | reference | no | n/a | `analytics_engineer` | |
| silver | `silver_<env>.ops` | `reject`, `dq_results`, `lineage`, `table_registry`, `standard_lint_results`, `schema_drift_events` | reject, reference | no | n/a | `data_engineer` | |
| gold | `gold_<env>.support_analytics` | `dim_topic` (dim), `fct_ticket` (fct), `agg_resolution_by_topic_month` (agg) | dim, fct, agg | no | certified | `analyst`, `business_user` | |
| gold | `gold_<env>.knowledge_health` | `agg_article_coverage`, `stale_article_report` (agg), `ai_ready_document` (reference) | agg, reference | no | certified | `analyst`, `business_user`, `data_engineer` (platinum build) | |
| platinum | `platinum_<env>.serving` | `kb_chunk`, `ticket_chunk` | serving | no | certified | `support_bot` (public tier), `agent_assist` (both tiers) | index versions kept: 2 |
| platinum | `platinum_<env>.serving` | `index_version`, `consumer_registry`, `serving_audit` | reference | no | n/a | `data_engineer` | |

Every entry needs `grain`, a business-language `description` and an empty `caveats` for certified tables. Platinum content tables must name their consumers (rule M8).

### 8.8 File sources dictionary

**Knowledge base** (JSON files `articles_<YYYYMMDD>.json` and `article_versions_<YYYYMMDD>.json`)

| File | Fields |
|---|---|
| Articles | `article_id` (integer), `product` (string), `tags` (array of slugs), `created_on` (date) |
| Article versions | `article_id`, `version` (integer), `title`, `status` (`published`, `deprecated`, `draft`), `published_on` (date), `deprecated_on` (date or null), `applies_from_release` (string), `applies_to_release` (string or null), `body` (text with the section headings of 7.2.3) |

**Product catalog** (CSV): `product.csv` (`product_id`, `product_name`, `platform`) and `release.csv` (`release_id`, `product_id`, `version`, `released_on`).

---

## 9. Stage scripts, settings and rules (orchestration-ready)

### 9.1 Settings and configuration files

**Configuration files**

| File | Holds |
|---|---|
| `config/settings.toml` | Environment, scale profile, seed, days to simulate, `run_date`, extraction overlap, embedding model ID and revision, chunk size and overlap, retention windows, `index_versions_kept`, sandbox lifetime |
| `config/eval_thresholds.toml` | Minimum metrics for promotion, set from measured baselines |
| `config/consumers.toml` | Consumer registry: consumer name, access tier, dummy API key |
| `config/standard.toml` | The medallion standard as data: layer and environment names, source and domain lists, naming patterns, retention |
| `config/registry/` | `table_registry.toml`: owner, steward, grain, description, certification and consumers per table |

#### 9.1.1 `config/settings.toml`

| Key | Default | Meaning |
|---|---|---|
| `environment` | `dev` | `dev`, `test` or `prod` |
| `scale_profile` | `dev` | `dev`, `demo` or `stress` |
| `seed` | `20260302` | Global seed |
| `start_date` | `2026-03-02` | First simulated day |
| `days_to_simulate` | `3` | Days `run_all` plays |
| `run_date` | `auto` | `auto` or a date whose processing you want to redo |
| `extraction_overlap_minutes` | `15` | Helpdesk extractor re-read window |
| `grace_runs` | `2` | Runs a held orphan message waits for its ticket |
| `embedding_model_id` | chosen in Spike S1 | A small open model whose vectors have 384 dimensions |
| `embedding_model_revision` | pinned in Spike S1 | Exact revision; part of every chunk hash |
| `embedding_dim` | `384` | Vector size; checked on every chunk |
| `embedding_batch_size` | `64` | Chunks per embedding call |
| `chunk_size_tokens` | `200` | Target chunk size (set by Spike S4) |
| `chunk_overlap_tokens` | `40` | Overlap between chunks of one section |
| `min_chunk_tokens` | `20` | Chunks below this are merged into the previous chunk |
| `max_chunk_tokens` | `320` | Hard upper limit |
| `chunker_version` | `c1` | Bump when chunking rules change; part of every chunk hash |
| `vector_candidates` | `50` | Candidates from vector search before fusion |
| `text_candidates` | `50` | Candidates from full-text search before fusion |
| `rrf_k` | `60` | Reciprocal rank fusion constant |
| `max_per_document` | `2` | Most chunks returned from one document |
| `top_k_default`, `top_k_max` | `5`, `20` | Result limits |
| `near_duplicate_ratio` | `95` | Similarity at or above which two tickets are near-duplicates |
| `index_versions_kept` | `2` | Retired index versions kept for rollback |
| `bronze_retention_days` | `30` | Retention for processed bronze data |
| `unresolved_alert_days` | `3` | Age at which an unprocessed file raises an alert |
| `sandbox_ttl_days` | `30` | Lifetime of sandbox objects |
| `api_host`, `api_port` | `127.0.0.1`, `8080` | Where the service listens |
| `latency_sample_size` | `200` | Queries used by the latency harness |
| `masking_salt` | `dev-only-salt` | Dummy salt |
| `inject_defects` | `true` in `dev`/`test`, `false` in `prod` | Turns defect injection on or off |
| `log_level` | `INFO` | Plain progress messages |

#### 9.1.2 `config/eval_thresholds.toml`

Keys: `hit_at_5_min`, `recall_at_5_min`, `recall_at_10_min`, `mrr_at_10_min`, `ndcg_at_10_min`, `stale_hit_rate_at_5_max` (default-mode, must be 0), `canary_leaks_max` (0), `pii_findings_max` (0), `internal_leaks_to_public_max` (0), `p95_latency_ms_max`, `index_lag_days_max` (0).

The file starts with the privacy and isolation limits set to 0 and **all quality and latency limits empty**. The promotion gate **refuses to promote** until a baseline run has filled them in. Hypotheses to start from, to be replaced by measurement: hit@5 0.90, MRR@10 0.60, nDCG@10 0.65, stale-hit rate 0.

#### 9.1.3 `config/consumers.toml`

One block per consumer: `consumer_id`, `tiers` (list: `public`, `internal`), `rate_limit_per_minute`, `api_key` (dummy), `owner`. Starter content: `support_bot` (`public`, 120 per minute) and `agent_assist` (`public`, `internal`, 60 per minute).

### 9.2 Stage scripts

Every batch stage is a plain Python file in `scripts/`. You run it by name. It reads `config/settings.toml`, does one job, writes a run-ledger entry, and stops with a clear message if its gate fails. Nothing is passed on the command line.

Every script: reads `config/settings.toml`; writes a `run_ledger`-style row in `silver_<env>.ops.lineage` and a run record at the start and end (`running`, then `succeeded`, `failed` or `blocked`); prints one plain sentence per major step; exits 0 on success and non-zero on a blocking gate.

| # | Script | Steps | Reads | Writes | Safe to re-run? | What can stop it | Example message |
|---|---|---|---|---|---|---|---|
| 01 | `01_make_truth.py` | 1. Run the topic bank lint (section 3.1 rules). 2. Generate products, releases, customers, agents, articles with versions and scenarios, tickets and messages with truth labels. 3. Build the evaluation set and write truth to `fixtures/truth/`. | Settings, topic bank, generator | Truth, eval set | Yes (same seed, same output) | Integrity checks | "Truth ready: 30 topics, 90 articles, 2,000 tickets, 200 eval queries." |
| 02 | `02_load_helpdesk_database.py` | 1. Create database `helpdesk_oltp`, schema `helpdesk`, tables and the application-maintained `updated_at`. 2. Load customers, agents, and the first 60% of tickets and messages. 3. Apply D-D01 to D-D05, D-D07, D-D08 text defects as the rows are loaded. 4. Compare counts with truth. | Truth | Helpdesk database | Yes (recreates) | Row counts differ from truth | "Helpdesk database ready: 800 customers, 1,200 tickets, 4,800 messages." |
| 03 | `03_render_knowledge_files.py` | 1. Render the knowledge-base article and version files and the product catalog files. 2. Apply D-D06 and plant canaries in 5 article bodies. 3. Write the ledger. | Truth | Source files, defect ledger | Yes | Ledger missing | "Knowledge files written: 90 articles, 270 versions; 1 unflagged stale version injected." |
| 04 | `04_simulate_helpdesk_day.py` | 1. Find the next simulated day. 2. Insert the day's new tickets and messages; apply D-D02 duplicates, D-D12 erasure requests, D-D13 bulk update, D-D14 late commits. 3. Write the day's knowledge-base delta files with D-D10 new versions. 4. Write the ledger. | Helpdesk database | Helpdesk changes | Yes (ledger prevents double-apply) | Ledger inconsistent | "Day 2 (2026-03-03): 300 tickets, 1,150 messages, 2 erasure requests, 2 article edits." |
| 05 | `05_extract_helpdesk.py` | Follow 9.3.1; apply the D-D09 extraction order defect when `inject_defects` is true. | Helpdesk database, watermarks | Extract files, watermarks | Yes (watermark moves only after success) | Counts differ from the source window | "Extracted 1,462 changed rows into 4 files." |
| 06 | `06_load_bronze.py` | Load extracts, knowledge files and product files into bronze with lineage; file registry; drift check (B-03); run B-01 and B-02. | Extract files, source files | Bronze | Yes (file registry) | Counts differ from files; drift report | "Bronze loaded: 5 sources, 3,912 rows, 0 drift events." |
| 07 | `07_apply_erasures.py` | Follow 9.3.5 steps 1 and 2; run B-04. | Bronze, helpdesk status | Bronze (redacted), purge register | Yes | Purge incomplete | "Erasures applied: 2 customers; 3 bronze files rewritten." |
| 08 | `08_build_silver.py` | Follow 9.3.2 to 9.3.4 and the typing rules of 8.2; erased customers handled per 9.3.5 step 3; held orphans retried. | Bronze | Silver, rejects | Yes (rebuild by business key) | Uniqueness, encoding, near-duplicates, PII check | "Silver built: 1,141 messages cleaned, 9 duplicates collapsed, 2 held, 4 rejected." |
| 09 | `09_check_silver.py` | Run S-01 to S-07. | Silver | DQ results | Yes | Any blocking check | "Silver checks: 7 passed, 0 failed." |
| 10 | `10_build_gold.py` | Build 6.5 tables including `ai_ready_document` (with certification fields from the registry). | Silver | Gold | Yes | Reconciliation | "Gold built: 7 tables; 1,980 documents ready for platinum." |
| 11 | `11_check_gold.py` | Run G-01 to G-04. | Gold | DQ results | Yes | Any blocking check | "Gold checks: 4 passed, 0 failed." |
| 12 | `12_build_platinum_index.py` | Run the erasure sweep of 9.3.5 step 5, then 7.6 and 7.7; run P-01 to P-06. | Gold `ai_ready_document` (certified only) | Candidate index | Yes (only changed chunks are re-embedded; erased content is tombstoned) | Length bounds, PII check on every chunk, embedding integrity | "Index 4 built: 4,120 chunks, 87 re-embedded, 4,033 reused; 18 chunks removed for erased tickets." |
| 13 | `13_evaluate_index.py` | Run the evaluation of 9.3.9 against the candidate: quality metrics, comparisons, canary scan, PII scan, tier isolation, latency harness; write `eval_summary`. | Candidate, eval set, canaries | Evaluation report | Yes (read-only) | Any metric below its threshold | "Evaluation: hit@5 0.94, MRR@10 0.71, canary leaks 0, internal leaks 0, p95 38 ms." |
| 14 | `14_promote_index.py` | Apply the gate of 9.3.9; on success flip the active version atomically. | Index versions | Active pointer | Yes (atomic flip) | Evaluation not passed | "Index 4 promoted; index 3 retired." |
| 15 | `15_start_api.py` | Start the service on `api_host` and `api_port` with the active index; print the address of the interactive API page. | Active index | Running service | Stateless | Health check | "Service running at http://127.0.0.1:8080 on index 4." |
| 16 | `16_check_api_contract.py` | Call the running service: schema of each endpoint; error codes; tier isolation; `include_deprecated` forbidden for the public tier; identical ranking for repeated queries; rate limit; behavior with no active index; P-07. | Running service | Contract report | Yes (read-only) | Contract mismatch | "Contract: 24 of 24 checks pass." |
| 17 | `17_check_standard.py` | Load the registry and `config/standard.toml`; list DuckDB and PostgreSQL objects; run rules M1 to M10; write `standard_lint_results`; regenerate `docs/data-catalog.md`; exit non-zero on any violation. | Registry, DuckDB and PostgreSQL catalog listings, declared privileges, lineage, settings | Data catalog page, lint report in `ops` | Yes (read-only apart from the report) | Any rule violation | "10 rules checked, 0 violations." |

Helpers: `run_all.py` calls 04 to 14 in order for each of `days_to_simulate` days, then 17; promotion happens only if script 13 passes (otherwise the run reports "held back: <reason>" and continues with the previous index). `rollback_index.py` points the service back to the previous index. `reset_everything.py` drops the helpdesk and platinum databases, removes the DuckDB files, `fixtures` outputs and extracts.

Order: 01 → 02 → 03 once; then 04 → 05 → 06 → 07 → 08 → 09 → 10 → 11 → 12 → 13 → 14 → 17 for each day; 15 and 16 once the service should run. `15_start_api.py` is a service, not a batch step. This order is the future orchestration graph.

### 9.3 Rules

#### 9.3.1 Helpdesk incremental extraction (script 05)

Same algorithm as the other projects: per table, select rows with (`updated_at`, primary key) after (`last_updated_at` minus `extraction_overlap_minutes`, 0), ordered by `updated_at` then primary key; write Parquet; move the watermark only after the file is written; `agent` and `customer` tables included. Silver removes duplicates by keeping the latest (`updated_at`, primary key).

#### 9.3.2 Message and article cleaning (script 08)

1. Repair encoding with a mojibake fixer; any remaining replacement characters → `R003` (rejected, irrecoverable).
2. Convert `<br>` and `<p>` to line breaks, strip other HTML tags, decode entities.
3. Remove quoted reply chains: lines starting with `>` and a block beginning with a line matching `On <text> wrote:` up to the end.
4. Remove signatures: for agent messages, from the line that matches a sign-off pattern (section 7.6) to the end; for customer messages, remove `Sent from my ...` lines.
5. Collapse repeated blank lines and spaces; trim.
6. Apply masking (section 9.3.3), then compute `body_length_chars` and `quality_flag` (definitions in section 8.0); truncate to 8,000 characters with `too_long`.
7. Compute `injection_flag` with the phrase patterns of section 7.6.

#### 9.3.3 Masking

Run Iki_PII_Masker value-based detection on all free text (messages, subjects, article bodies, notes), replacing matches with typed placeholders `[EMAIL]`, `[PHONE]`, `[CARD]`, `[ID]`. Names in free text are **not** detected (documented limit; structured name columns are handled by the profile). Run `verify` on the result; any finding blocks the stage. Whether typed or untyped placeholders retrieve better is measured in the sandbox (Spike S4) and the winner recorded.

#### 9.3.4 Near-duplicate tickets

Within the same customer and product and a window of 3 days, normalize the opening message (lower-case, strip greeting and closing lines, collapse spaces) and compare with the similarity ratio; at or above `near_duplicate_ratio` the later ticket is a duplicate of the earlier one. `duplicate_cluster_id` is the lowest `ticket_id` in the cluster; every other member has `is_duplicate` true.

#### 9.3.5 Erasure (script 07 and the platinum sweep)

1. Find customers whose latest bronze version has `erased_at` set.
2. **Bronze:** rewrite every bronze file that holds their rows, replacing personal fields and message bodies with `[ERASED]`; record each rewrite in `bronze_purge_register` with checksums before and after.
3. **Silver:** set `is_erased` on the customer and their tickets; replace message text with `[ERASED]`; drop the personal fields (already absent).
4. **Gold:** erased tickets keep only non-personal metrics; they are excluded from `ai_ready_document`.
5. **Platinum:** in script 12, delete every chunk derived from erased tickets from **every retained index version** (so a rollback cannot bring them back), then build the candidate without them; record counts in the run ledger.

#### 9.3.6 Chunking (script 12)

1. Documents come only from gold `ai_ready_document` with `quality_ok` true (and certified).
2. Articles are split into sections by the headings of 7.2.3. A section that fits in `chunk_size_tokens` is one chunk. A longer section is split into sentence windows: add sentences until the budget is reached, then start the next chunk with the last sentences that total at most `chunk_overlap_tokens`.
3. Every chunk is prefixed with the document title and section name.
4. A chunk below `min_chunk_tokens` is merged into the previous chunk of the document; a single short document is one chunk; no chunk exceeds `max_chunk_tokens` (split harder if needed).
5. Tickets use one text split the same way. Token counts come from the embedding model's tokenizer.
6. `chunk_id` and `content_hash` as defined in 8.4.
7. A chunk is flagged `injection_suspected` if its document's `injection_flag` is true.

#### 9.3.7 Embedding and index build (script 12)

1. Create an `index_version` row with status `building`.
2. For each chunk, if the **active** version has the same `chunk_id` and `content_hash`, copy its embedding; otherwise embed in batches of `embedding_batch_size` and L2-normalize.
3. Verify each vector: dimension equals `embedding_dim`, no missing or non-finite values, norm within 1 ± 0.001.
4. Insert the chunk rows with the new `index_version`; build the full-text vector; build the vector index according to Spike S2.
5. Run the P-checks of section 10.1; if they pass, set the status to `candidate`.
6. Chunks of documents that are no longer present (deleted articles, erased tickets) are simply absent from the new version.
7. After the build, delete retired versions beyond `index_versions_kept` (oldest first).

#### 9.3.8 Search (service)

1. Resolve the consumer and its tiers from the API key; enforce `rate_limit_per_minute`.
2. Embed the query with the active version's model and normalize.
3. Candidate filters: `index_version` = active; `visibility_tier` in the consumer's tiers; `is_current` true unless `include_deprecated` (internal tier only); `product` if given; exclude `injection_suspected` for the public tier.
4. **Vector search:** nearest `vector_candidates` by cosine distance. **Text search:** `text_candidates` ranked by full-text rank for the query terms.
5. **Fusion:** reciprocal rank fusion: score = sum over the two lists of 1 ÷ (`rrf_k` + rank); ties broken by `chunk_id`.
6. Keep at most `max_per_document` chunks per document; return the top `top_k`.
7. **Context endpoint:** run the search with `top_k` 20, then add passages in rank order until `max_tokens` is reached, at most `max_per_document` per document; set `truncated` if any passage was dropped.
8. Write one `serving_audit` row (query hash only).

#### 9.3.9 Evaluation and promotion (scripts 13 and 14)

**Metrics (per query, then averaged):** `hit@k` = 1 if any grade 1 or 2 article is in the top k; `recall@k` = relevant articles (grade 1 or 2) in the top k ÷ min(k, total relevant); `MRR@10` = 1 ÷ rank of the first relevant article (0 if none in the top 10); `nDCG@10` with grades 2 and 1 (gain 3 and 1, standard log discount); `stale-hit rate@5` = deprecated chunks in the top 5 ÷ 5, measured two ways: **default mode** (the live behavior, must be 0) and **unfiltered mode** (informational, shows ranking quality).

**Comparisons:** keyword only, vector only and hybrid, each on the full eval set; the table is stored in `eval_summary` and in the README.

**Other measurements:** canary leaks (canaries in any chunk text or any API response across all eval queries and a full chunk scan); PII findings from `verify` on all chunk text; internal-tier chunks returned to a public-tier consumer; latency p50, p95, p99 over `latency_sample_size` queries (concurrency 1); index lag in simulated days between a source change and promotion.

**Gate:** every quality and latency threshold in `eval_thresholds.toml` must be set and met, and every privacy and isolation count must be 0. If a threshold is empty the gate fails with the message "baseline not set".

**Promotion:** in one transaction set the candidate to `active` with `promoted_at`, set the previous active to `retired` with `retired_at`; the service reads the active version on each request, so no restart is needed. **Rollback** (helper script): set the most recent retired version back to `active`.

---

## 10. Quality and test strategy

### 10.1 Quality check catalog

| ID | Layer | Check | Severity | Threshold |
|---|---|---|---|---|
| B-01 | Bronze | Rows ingested equal rows in the extract or file | blocking | Exact |
| B-02 | Bronze | Files processed once only | blocking | Exact |
| B-03 | Bronze | Drift: unknown fields in source files | blocking | Not in `approve_drift` |
| B-04 | Bronze | Erased customers still present in bronze text | blocking | 0 after script 07 |
| S-01 | Silver | Keys unique: `ticket_id`, `message_id`, (`article_id`, `version`) | blocking | Exact |
| S-02 | Silver | Held orphan messages older than `grace_runs` | blocking | 0 |
| S-03 | Silver | Replacement characters remaining in cleaned text | blocking | 0 |
| S-04 | Silver | `verify` pass on all masked text | blocking | 0 findings |
| S-05 | Silver | Exactly one `is_current` version per `article_id` | blocking | Exact |
| S-06 | Silver | Duplicate clusters have one canonical ticket each | blocking | Exact |
| S-07 | Silver | Registry complete for every silver table | blocking | Exact |
| G-01 | Gold | `fct_ticket` rows equal non-duplicate silver tickets | blocking | Exact |
| G-02 | Gold | `ai_ready_document` contains no erased, duplicate or unflagged-empty text | blocking | 0 |
| G-03 | Gold | Certification fields complete for every gold table | blocking | Exact |
| G-04 | Gold | Resolution hours within 0 to 2,000 | warning | Any outside |
| P-01 | Platinum | Chunk tokens between `min_chunk_tokens` and `max_chunk_tokens` | blocking | Exact |
| P-02 | Platinum | `verify` on all chunk text | blocking | 0 findings |
| P-03 | Platinum | Embedding dimension, finiteness and norm | blocking | Exact |
| P-04 | Platinum | Chunk count equals the count expected from `ai_ready_document` | blocking | Exact |
| P-05 | Platinum | One model, revision and chunker version per index version | blocking | Exact |
| P-06 | Platinum | Lineage: inputs are certified gold only | blocking | Exact |
| P-07 | Platinum | Public-tier queries never return `injection_suspected` or internal chunks | blocking | 0 |

### 10.2 Evaluation and oracle tests

**Retrieval evaluation**

| Item | Detail |
|---|---|
| Queries | Masked ticket texts from the eval set |
| Relevance | Graded from truth labels: grade 2 = current articles for the same topic, product and scenario; grade 1 = current articles for the same topic and product; grade 0 = all others |
| Metrics | hit@5, recall@5, recall@10 (capped at the number of relevant articles), MRR@10, nDCG@10, **stale-hit rate@5** (default mode must be 0; unfiltered mode informational) |
| Comparison | Keyword-only (Postgres full-text) vs vector-only vs hybrid fusion; record the winner and why |
| Thresholds | Set from measured baselines, recorded in an ADR, then enforced by the promotion gate |

**Oracle and contract tests**

| ID | Test | Proves |
|---|---|---|
| O1 | Promotion is blocked when eval metrics fall below the recorded thresholds | Gate works |
| O2 | Canary identifiers appear in no silver text, platinum chunk or API response, across all eval queries and a full chunk scan | Privacy as a measurable property |
| O3 | `verify` finds zero raw PII patterns in `serving.kb_chunk` and `serving.ticket_chunk` | Masking |
| O4 | Public-tier calls never return internal-tier chunks | Tier isolation |
| O5 | Deprecated versions are not returned by default; stale-hit rate stays under the threshold | Freshness correctness |
| O6 | Re-running script 12 re-embeds nothing; changing one article re-embeds only its chunks | Incremental indexing |
| O7 | Promote then roll back restores identical search results | Lifecycle safety |
| O8 | Flagged (instruction-like) chunks are excluded from the public tier | Content safety |
| O9 | Contract tests: response schema, error codes, version fields, deterministic ranking per index version | Serving contract |
| O10 | Latency harness reports percentiles for a stated corpus size and machine | Measured performance |
| O11 | Bronze-derived current helpdesk state equals the OLTP tables; bulk same-timestamp updates and late commits lose no rows | Incremental extraction correctness |
| O12 | After an erasure request, the customer's text is absent from silver and platinum within one cycle, bronze rows are redacted, and no search or context call returns it | Erasure propagation |
| O13 | Source-swap drill: the same helpdesk content delivered by a second vendor's export shape leaves silver and gold definitions unchanged, produces identical chunk content hashes, and keeps evaluation metrics within tolerance | Silver and platinum survive a source migration |
| O14 | The standard lint passes on the real platform with zero violations and reports every seeded violation in the negative fixtures (bronze schema named for a domain, uncertified gold table, analyst privilege on bronze, platinum table reading silver text, table without owner, platinum table without a named consumer) | The ten-mistakes rules work |

CI: Postgres+pgvector service container; `dev` profile; embeddings from the cached model; all oracle tests except the heavy latency run.

---

## 11. Repository structure (layout only)

```
support-ai-serving-layer/
  README.md                  scope, quick start, serving contract summary, eval results, limits
  .env.example               dummy database credentials
  config/
    settings.toml
    eval_thresholds.toml
    consumers.toml
    masking_profile.yaml     Iki_PII_Masker profile
    standard.toml            the medallion standard as data: layer and environment names, source and domain lists, naming patterns, retention
    registry/                table_registry.toml
  data/
    topic_bank/              authored topics, symptom phrases, resolutions
  docs/
    adr/                     topic-bank decision, chunking, masking placeholders, fusion, thresholds, watermark extraction
    serving-contract.md      the contract in section 8.5, versioned
    runbook.md               build, promote, rollback, re-index, erasure handling
    data-model.md
    standard/                five documents: naming convention, layer-owner matrix, access model checklist, governance checklist, platinum and semantic decision
    data-catalog.md          generated by script 17 from the registry
  scripts/
    01_make_truth.py ... 17_check_standard.py
    run_all.py
    rollback_index.py
    reset_everything.py
  src/support_ai/
    settings.py              loads settings; builds every catalog, schema and table name
    generate/                truth, render, corrupt, canaries, eval set
    helpdesk/                OLTP schema, daily simulator, incremental extractor
    pipeline/                bronze, silver, gold builders, erasure step
    platinum/                chunker, masking verification, embedding, index lifecycle
    quality/                 assertions, near-duplicate checks
    standard/                registry loader and the ten lint rules
    eval/                    metrics, harness
    api/                     FastAPI app, schemas, consumer registry
  sql/                       platinum schema, assertions
  tests/                     unit, integration, oracle, contract
  docker/                    compose (PostgreSQL + pgvector, API)
  .github/workflows/
```

---

## 12. Documentation deliverables

README: why platinum exists here; the honest constraint on generated text; architecture; quick start; naming standard; defect catalog; evaluation results table (keyword vs vector vs hybrid); privacy proof (canary result); limits ("local model, synthetic corpus, CPU only"); how a real consumer would integrate. ADRs, serving-contract doc, runbook, and a short demo (search → promote a new index → roll back). The five standard documents (section 6.2) are part of the deliverable.

---

## 13. Milestones and exit criteria

| Milestone | Work | Evidence that closes it |
|---|---|---|
| M0 Spike | Section 14 | One ADR page per spike with the pass/fail result from section 14 |
| M1 Foundation | Compose, catalogs, topic bank, truth generator, helpdesk database load, knowledge-file renderers | Compose starts PostgreSQL with pgvector; topic bank lint passes (30 topics, disjoint phrasing); scripts 01 to 03 run from a clean checkout; the helpdesk database and knowledge files exist |
| M2 Bronze and silver | Helpdesk simulator and incremental extractor, bronze load, erasure step, silver cleaning, deduplication and masking | Scripts 04 to 09 run for 3 days; O11 passes (extraction equivalence under bulk and late-commit updates); B-04 shows no erased text left in bronze; canaries absent from silver (the silver part of O2); S-01 to S-07 pass |
| M3 Gold | Analytics and knowledge-health marts | G-01 to G-04 pass; `ai_ready_document` exists, certified, and contains no erased, duplicate or empty text |
| M4 Platinum build | Chunking, verification, embedding, index versions | Script 12 builds an index; P-01 to P-06 pass; O6 passes (a re-run re-embeds nothing; one edited article re-embeds only its chunks); O3 passes on the candidate |
| M5 API and evaluation | Endpoints, consumer registry, eval harness, gates | Scripts 13 to 16 run; baseline thresholds recorded in `eval_thresholds.toml` and an ADR; O1, O4, O5 and O9 pass |
| M6 Hardening and polish | Canaries across everything, rollback, latency report, source-swap drill, standard lint, the five standard documents, demo | O2, O7, O8, O10, O12, O13, O14 pass; the README quick start works for a person who has not seen the project; latency report included; demo recorded |

---

## 14. Risks and day-one spikes

| Spike | Question | Pass when | If it fails |
|---|---|---|---|
| S1 | Embedding throughput and image size for the chosen small model on CPU | The chosen model embeds 1,000 chunks of 200 tokens in 60 seconds or less on CPU, produces 384-dimension vectors, and the container image builds and runs with no network after the first build | Choose a smaller model or lower the `demo` profile |
| S2 | pgvector index type (HNSW vs IVFFlat) at demo size: build time, recall, query latency | At 150,000 vectors, the approximate index returns at least 95% of the exact top 10 and p95 query time is 50 ms or less; record build time | Use exact search at demo scale and document |
| S3 | Iki_PII_Masker value-based detection recall on free text with planted canaries; what its redaction output looks like | At least 95% of 1,000 planted phones and e-mails and 100% of 50 canaries are found; note what the redaction output looks like | Add a stricter post-step; record residual recall |
| S4 | Chunk size and overlap grid on the eval set | On the sandbox evaluation, the best of chunk sizes 120, 200, 300 with overlap 0 or 40 is chosen by nDCG@10; typed and untyped placeholders are compared | Keep the defaults and record the measured result |
| S5 | Does hybrid fusion beat the better single method on the eval set? | Hybrid beats the better single method on nDCG@10 by 0.01 or more | Ship the better single method and document |
| S6 | Postgres full-text configuration for technical tokens (error codes, versions) | Queries containing error codes and version strings reach hit@5 of 0.90 or more with the chosen configuration | Add a simple custom tokenization step |
| S7 | Offline model caching inside the container image | After the first run, the service and the index build start with the network disabled using the cached model | Mount a model cache volume |
| S8 | Does the watermark extractor with an overlap window capture every change under concurrent writes, and does the erasure path reach bronze, silver and platinum in one cycle? | With concurrent writers, no change is lost across 1,000 test changes; one erasure request is fully applied (bronze rewritten, silver and gold cleaned, chunks removed from all retained versions) within a single `run_all` cycle | Add a trigger maintaining `updated_at`; widen the overlap; run the erasure step as its own pass |

### 14.1 Assumptions and open items

| Item | Assumption now | Resolved by |
|---|---|---|
| Embedding model and revision | Not chosen | Spike S1 |
| Vector index type and parameters | Not chosen | Spike S2 |
| Chunk size, overlap, placeholder style | Defaults in settings | Spike S4 |
| Evaluation thresholds | Empty; promotion refused until set | First baseline run; recorded in an ADR |
| Names in free text | Not detected by the masker | Stated limit; measure in Spike S3 |
| The 24 topics not fully authored | Titles fixed; phrasings and steps to be written to the template | Bank lint enforces the rules |
| `inject_defects` in production-like runs | Off in `prod` | Setting |

---

## 15. Orchestration-ready notes and production map

| Local stand-in | Production |
|---|---|
| PostgreSQL + pgvector | A managed vector database or search engine |
| Local embedding model | A hosted embedding service (with data-handling review) |
| Static consumer registry and keys | An API gateway with an identity provider |
| `run_all` script calling numbered scripts | An orchestrator calling the same scripts in the same order (section 9); promotion as a gated, approval-based task |
| Python incremental extractor | A managed ingestion connector or change-data-capture service |
| Reference-machine latency | Load tests on target infrastructure |

---

## 16. From design to codebase

This document is the map; the repository is the territory. This section says where each part of it lands in code and in what order to write it.

**Where things go**

| Document section | Lands in | First thing to write |
|---|---|---|
| 3 The honest constraint | `data/topic_bank/`, `docs/adr/` | The topic bank (about 30 topics) and an ADR that says generated text carries no meaning |
| 5 Tool stack | `pyproject`, lock file, `docker/` | Skeleton, locked dependencies, compose file with PostgreSQL and pgvector |
| 6 Naming standard | `src/support_ai/settings.py` | One function that builds every catalog, schema and table name. No name is typed by hand elsewhere |
| 6.1 to 6.6 The standard | `src/support_ai/standard/`, `config/standard.toml`, `config/registry/`, `docs/standard/` | The registry file and the naming-lint rule first, so every table is checked from the first day |
| 7 Synthetic data | `src/support_ai/generate/` | Truth with topic labels, renderers, the defect injector, the canary planter, the evaluation set |
| 8 Data models | `sql/`, `src/support_ai/pipeline/`, `src/support_ai/platinum/` | Table definitions as SQL files; one builder module per layer |
| 8.6 Helpdesk OLTP | `src/support_ai/helpdesk/` | Schema, daily simulator, incremental extractor |
| 8.5 Serving contract | `docs/serving-contract.md`, `src/support_ai/api/` | The contract document first, then the response models |
| 9 Stage scripts | `scripts/` | Thin scripts: read settings, call a function, write the ledger, print one sentence |
| 10 Tests | `tests/` | Evaluation harness and canary check before the index builder; contract tests before the API |

**Coding conventions**

- Scripts stay thin; the work lives in `src/support_ai/` functions.
- Plain functions over classes unless state truly needs a class.
- SQL lives in `.sql` files.
- Anything someone may want to tune (chunk size, overlap, model, thresholds) lives in a settings file, never in code.
- Every script records a ledger row at the start and the end.
- Safe to re-run means: a chunk is re-embedded only if its content, the model or the chunker version changed; erased content is tombstoned, never silently dropped.
- Log in plain sentences ("Index build: 150,212 chunks, 311 changed, 0 flagged for PII").
- No secrets in the repository; `.env.example` and `config/consumers.toml` hold dummy values.

**Build sequence (matches the milestones)**

1. Skeleton, settings, naming function, ADRs, topic bank. Also the registry file and the naming-lint rule, so every table is checked from the first day.
2. Compose with PostgreSQL and pgvector; truth (01) and helpdesk database (02).
3. Knowledge files and defect ledger (03); simulator and extractor (04, 05), with oracle test O11.
4. Bronze (06) and the erasure step (07).
5. Silver (08, 09): cleaning, deduplication, masking, erasure applied.
6. Gold (10, 11).
7. Chunker, PII re-scan and embedding (12) on the small profile.
8. Evaluation harness and gates (13); promotion and rollback (14, helper).
9. API and contract tests (15, 16).
10. Canary checks across everything, erasure test O12, latency report.
11. The source-swap drill, the remaining lint rules (script 17) and the five standard documents.
12. README, runbook, demo.

---

## 17. How to run it, end to end

### 17.1 What you need

Docker running; Python 3.11 or newer; `uv`; enough free memory for PostgreSQL with pgvector and CPU embedding. The embedding model is downloaded once and then cached; for offline use it is baked into the image. Start with the `dev` profile.

### 17.2 The settings file

Every setting, with its default and meaning, is listed in the settings reference (section 9.1).

### 17.3 One-time setup

1. Clone the repository and run `uv sync`.
2. Copy `.env.example` to `.env`.
3. Start the database with `docker compose up -d`.
4. Check `config/settings.toml` (`scale_profile = "dev"`) and `config/consumers.toml` (two dummy consumers: a public one and an internal one).

### 17.4 The first run

| Step | You run | You should see |
|---|---|---|
| 1 | `python scripts/01_make_truth.py` | Topics, articles, tickets, relevance map and canaries written |
| 2 | `python scripts/02_load_helpdesk_database.py` | "Helpdesk database ready: 2,000 tickets, 4 tables" |
| 3 | `python scripts/03_render_knowledge_files.py` | Knowledge and product files written; defect ledger saved |
| 4 | `python scripts/run_all.py` | One block per simulated day: tickets simulated, extracted, loaded, erasures applied, silver and gold built and checked, index built, evaluated and promoted (or held back with the reason) |
| 5 | `python scripts/15_start_api.py` | The service starts and reports the active index version |
| 6 | `python scripts/16_check_api_contract.py` | Contract tests pass |
| 7 | `python scripts/17_check_standard.py` | "10 rules checked, 0 violations" and the data catalog page written |
| 8 | `pytest tests` | Oracle tests pass, including the canary and erasure tests |

### 17.5 What the whole process does, in plain words

1. The helpdesk system receives a new day of tickets, replies, edits and, on some days, a customer's request to be erased. The knowledge base and product catalog arrive as files.
2. The extractor copies only the rows that changed since last time. Bronze stores them as they came.
3. The erasure step finds customers who asked to be erased and redacts their rows everywhere it can.
4. Silver cleans the text (fixes broken characters, strips email signatures and quoted replies), merges near-duplicate tickets, replaces personal details and sets aside bad rows with a reason.
5. Gold builds the support analytics (resolution times by topic) and the knowledge-health reports (which topics lack current articles).
6. The platinum step cuts the text into chunks, scans every chunk for personal data again, turns the chunks into vectors, and writes a new candidate index. Only changed chunks are re-embedded.
7. The evaluation checks that the right articles are found, that none of the planted canary values appear anywhere, that internal content never reaches the public tier, and that stale articles do not outrank current ones. Only a passing candidate becomes the active index; the previous one is kept for rollback.
8. The service answers questions from the active index, and the contract tests check what it promises.
9. Finally the standard check compares what exists in the platform with the registry and the ten rules from the video, and writes the data catalog page.

### 17.6 Trying the service

Open the interactive API page that the service provides in your browser and try the search endpoint with a question such as a ticket description. You should see ranked passages with their article and version, a score, and no personal data. Try it with the public consumer and the internal one to see the tiers differ.

### 17.7 Replay, rollback and reset

- **Replay a day's processing:** set `run_date` in the settings and re-run scripts 06 to 14; results are identical.
- **Roll back the index:** run `python scripts/rollback_index.py`; searches return to the previous version.
- **Start clean:** run `python scripts/reset_everything.py`, then repeat the first run.

### 17.8 If something goes wrong

| Symptom | Likely cause | What to do |
|---|---|---|
| Promotion is held back | Evaluation below a threshold | Read the report; thresholds live in `eval_thresholds.toml` and the ADR explains how they were set |
| Embedding is very slow | Model too large for the machine, or scale too high | Use a smaller model or the `dev` profile (spike S1) |
| A canary shows up in results | A masking gap | The report names the table and column; extend the masking profile and re-run silver |
| Extraction returns nothing | Watermark stuck or overlap too small | Check the watermark table; widen the overlap |
| An erased customer's text is still searchable | Erasure step did not run before the platinum build | Check the order in `run_all` and the purge register |

---

## 18. Interview talking points

- Why platinum is justified here and what would make it unjustified.
- Why generated text cannot support a retrieval evaluation, and how the topic bank solves that honestly.
- How canaries turn "we masked PII" into a testable claim.
- How you compared keyword, vector and hybrid retrieval, and what you did with the result.
- How blue/green index promotion and rollback work, and what the contract promises consumers.
- How an erasure request travels from the transactional database to the search index, and how you tested it.
- How you made the video's standard testable: the registry, certification and ten lint rules, including the negative fixtures that prove the lint catches violations.

---

## 19. Standard conformance checklist

Every item below is checked automatically by script 17 (rules M1 to M10, section 6.6); this list is the human-readable version.

- [ ] Catalog names carry layer and environment; bronze by source, silver and gold by domain, platinum by serving purpose
- [ ] Bronze is raw intake; nothing is stored there indefinitely without a decision
- [ ] Silver holds reusable cleaned entities, not per-consumer shaping
- [ ] Gold tables state grain and owner
- [ ] Platinum has a documented contract, named consumers, and enforced gates
- [ ] Masking is verified (twice) before any text can be embedded
- [ ] Every layer has an owner, a failing gate and an access rule
- [ ] No experimental content enters platinum without evaluation
