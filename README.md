# Support AI Serving Layer

![Main Logo](./assets/image.png)

From a live helpdesk database to a governed, evaluated search API for AI assistants: a medallion data platform (bronze, silver, gold, platinum) with PII masking,
automated quality gates, an evaluation gate in front of every release, and a simulator that injects realistic data defects so the pipeline is proven rather than
assumed to be correct.

![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16%20%2B%20pgvector-336791)
![DuckDB](https://img.shields.io/badge/DuckDB-lake%20layers-FFC800)
![FastAPI](https://img.shields.io/badge/FastAPI-retrieval%20API-009688)
![License](https://img.shields.io/badge/license-MIT-green)

## Table of contents

1. [Overview](#1-overview)
2. [Architecture](#2-architecture)
3. [Technology stack](#3-technology-stack)
4. [Getting started](#4-getting-started)
5. [Command reference](#5-command-reference)
6. [Configuration](#6-configuration)
7. [Repository map](#7-repository-map)
8. [Data model](#8-data-model)
9. [Serving API](#9-serving-api)
10. [Data quality and governance](#10-data-quality-and-governance)
11. [Design decisions](#11-design-decisions)
12. [Operations and recovery](#12-operations-and-recovery)
13. [Security](#13-security)
14. [Project status and limitations](#14-project-status-and-limitations)
15. [Troubleshooting](#15-troubleshooting)
16. [License and acknowledgements](#16-license-and-acknowledgements)

---

## 1. Overview

A support team records tickets and messages in a PostgreSQL helpdesk database and keeps its how-to articles in files. Support assistants (a chatbot, an agent-assist
tool) need to find the right article or past resolution for a new problem, without seeing customer identities, without returning outdated advice, and without anyone
having to take it on trust that the pipeline is right. Real data is never clean: customers submit the same ticket twice, text arrives with broken encoding or HTML, an
old article version stays marked as published, a customer asks to be erased, and a row commits a few minutes late.

This project builds the whole path from source to answer and makes each of those problems a first-class, checked scenario.

**What it does**

- Copies changes out of the helpdesk database incrementally (a watermark per table plus an overlap window), without querying the live system for analysis.
- Lands the changes untouched in **bronze**, builds **silver** (clean, masked, deduplicated, latest version per key) and **gold** (certified marts and `ai_ready_document`).
- Chunks and embeds the gold documents into **platinum**, a versioned index in PostgreSQL with pgvector, served by a read-only API with access tiers.
- Simulates the helpdesk day by day and injects 14 families of defects; 11 are recorded row by row in a ground-truth ledger that the pipeline never reads.
- Evaluates every candidate index (quality, privacy, tier isolation, latency) and refuses to promote on a guess; stops, rather than guesses, when a person must decide (exit code `2`).
- Proves itself: an independent reconciliation reads the source database and compares every layer by count and by content.

**Features**

| Area                 | Capability                                                                                                                                                                                               |
| -------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Ingestion            | Watermark extraction that moves only after the file is written; overlap window for late commits; duplicate re-reads collapsed in silver                                                                  |
| Correctness          | Loading bronze twice loads nothing twice; silver is rebuilt by business key; rebuilding an unchanged index re-embeds nothing                                                                             |
| Late and broken data | Orphan messages held, then released or rejected after a grace period; unrepairable text rejected with a reason code; nothing silently dropped                                                            |
| Schema evolution     | An unknown source column blocks the load until it is reviewed and approved                                                                                                                               |
| Privacy              | Typed placeholders (`[EMAIL]`, `[PHONE]`, `[CARD]`, `[ID]`), keyed hashes, a second verification pass, planted canary values, right to erasure across raw files, tables and every retained index version |
| Modelling            | Fact and aggregate tables in gold; one `ai_ready_document` table (articles and resolved tickets) as the only input to platinum                                                                           |
| Serving              | Hybrid search (vector plus full text, rank fusion), public and internal tiers, provenance on every result, audit log without query text                                                                  |
| Releases             | Candidate index, promotion gate, atomic blue/green swap, one-command rollback                                                                                                                            |
| Governance           | Table registry, access model, generated data catalog, and a lint (rules M1 to M10) that turns the medallion standard into automated checks                                                               |
| Operability          | One CLI, a run ledger and quality results stored in the lake, lineage per table, plain one-sentence output from every stage                                                                              |

---

## 2. Architecture

```mermaid
flowchart LR
    SIM[Workload simulator<br/>stage 04] --> OLTP[(OLTP PostgreSQL<br/>helpdesk_oltp)]
    FILES[/Knowledge and product files/] --> BRONZE
    OLTP -->|stage 05 extract| EX[/Parquet extracts/]
    EX -->|stage 06 load bronze| BRONZE[(Bronze<br/>raw rows + lineage)]
    BRONZE -->|stage 08 build silver| SILVER[(Silver<br/>masked, deduplicated)]
    SILVER -->|stage 10 build gold| GOLD[(Gold<br/>certified marts +<br/>ai_ready_document)]
    GOLD -->|stage 12 build index| PLAT[(Platinum<br/>PostgreSQL + pgvector)]
    PLAT -->|stage 13 evaluate, 14 promote| LIVE{{Active index version}}
    LIVE --> API[Retrieval API<br/>stage 15]
    OLTP -. stage 18 reconcile .-> GOLD
```

| Layer        | Storage                                                    | Contract                                                                                                        |
| ------------ | ---------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------- |
| **OLTP**     | PostgreSQL database `helpdesk_oltp`                        | The operational source: customers, agents, tickets, messages, each row with `updated_at`                        |
| **Bronze**   | Lake catalog `bronze_<env>`                                | Raw rows as extracted plus lineage, organised by source system, append-only; rewritten only by the erasure step |
| **Silver**   | Lake catalog `silver_<env>`                                | Latest version per key, cleaned, PII masked, near-duplicates flagged, rejects kept with a reason code           |
| **Gold**     | Lake catalog `gold_<env>`                                  | Certified data products with an owner, grain and consumers; reads silver only                                   |
| **Platinum** | PostgreSQL database `platinum_<env>` (schema `serving`)    | Versioned, evaluated search index with an access contract; reads certified gold only                            |
| **Ops**      | Schema `ops` in every lake catalog, plus `serving.lineage` | Run ledger, quality results, rejects, schema-drift events, lineage, registry, lint results                      |

The **lake** layers (bronze, silver, gold) live in DuckDB database files, one per catalog, or optionally in [MiniLake](https://dmux.github.io/minilake), a local emulator of
the Databricks API (`--lake minilake`). Both give identical results. **Platinum always lives in PostgreSQL with pgvector**: the emulator does not implement vector search.

---

## 3. Technology stack

| Concern                    | Choice                                                                                        |
| -------------------------- | --------------------------------------------------------------------------------------------- |
| Language                   | Python 3.11 or newer                                                                          |
| Operational and serving DB | PostgreSQL 16 with the pgvector extension (one container, two databases)                      |
| Lake layers                | DuckDB (attached database files) or the MiniLake Databricks-API emulator via `databricks-sdk` |
| Files and fixtures         | Parquet through PyArrow and Polars                                                            |
| Configuration              | pydantic-settings (`config/settings.toml`, `SAI_<KEY>` variables, `.env`)                     |
| Text cleaning              | ftfy (encoding repair), RapidFuzz (near-duplicate detection)                                  |
| PII masking                | Local span redaction; Iki_PII_Masker as a second verification pass                            |
| Embeddings                 | fastembed (real local model, optional) or a deterministic offline stand-in (`hashing`)        |
| Serving                    | FastAPI and Uvicorn                                                                           |
| Supporting services        | Docker Compose: PostgreSQL + pgvector (and, optionally, MiniLake)                             |

---

## 4. Getting started

### Prerequisites

- Python 3.11 or newer and `pip`
- Docker with the Compose plugin (`docker compose`), used only for the supporting services. Any PostgreSQL 16 with the `vector` extension works instead: set `PG_HOST`,
  `PG_PORT`, `PG_ADMIN_USER` and `PG_ADMIN_PASSWORD` in `.env`.
- Optional: `psql`, the PostgreSQL command-line client, for the inspection commands below (any SQL client works)

### Install

The Python code runs directly on your machine in a virtual environment; there is no packaging step.

```bash
git clone <repository-url> support-ai-serving-layer
cd support-ai-serving-layer

python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
python3 sai.py install               # pip install -r requirements.txt

cp .env.example .env                 # local development values only
```

Two optional extras: `python3 sai.py install --embeddings` (fastembed, a real local embedding model) and `python3 sai.py install --minilake` (the Databricks-API emulator).

### Start the local stack and verify the environment

```bash
python3 sai.py up                    # PostgreSQL + pgvector on :5432 (add --minilake for the emulator on :8000)
python3 sai.py check                 # Python, packages, configuration, Docker and the PostgreSQL port
```

`settings.toml` defaults to the real embedding model (`embedding_backend = "fastembed"`), which needs the extra above and a one-time model download. For a first run
without a download use the built-in offline stand-in with `--embedding hashing` (the examples below do).

### Run the pipeline

```bash
python3 sai.py run --fresh --record-baseline --embedding hashing
```

`--fresh` resets the environment first. `--record-baseline` is for first-time demos: the promotion gate refuses to promote until evaluation thresholds exist, and this flag
writes them into `config/eval_thresholds.toml` from the first measured run. Without it the pipeline completes, but promotion is held back by design:

```text
[14_promote_index] BLOCKED: held back: baseline not set (empty: hit_at_5_min, recall_at_5_min, recall_at_10_min, mrr_at_10_min, ndcg_at_10_min, p95_latency_ms_max)
```

Review the evaluation report in `reports/`, record the thresholds with `python3 sai.py baseline`, then promote with `python3 sai.py stage 14`.

Abridged output of a finished run (dev profile, offline embedder; counts vary with the seed and profile; captured before the folder rearrangement described in
[section 14](#14-project-status-and-limitations)):

```text
[04_simulate_helpdesk_day] Day 3 (2026-03-05): 206 tickets, 814 messages, 1 erasure request(s), 2 article edit(s).
[05_extract_helpdesk] Extracted 1,285 changed rows into 4 files (1 ticket row(s) held for the next cycle).
[06_load_bronze] Bronze loaded: 5 files, 1,289 rows, 0 drift events, 19 files already loaded.
[07_apply_erasures] Erasures applied: 3 customer(s) erased in total; 6 bronze file(s) rewritten this run.
[08_build_silver] Silver built: 7,060 messages cleaned, 21 duplicates collapsed, 4 held, 5 rejected, 379 article versions.
[09_check_silver] Silver checks: 7 passed, 0 failed.
[10_build_gold] Gold built: 6 tables; 1,799 documents ready for platinum.
[11_check_gold] Gold checks: 5 passed, 0 warning(s)
[12_build_platinum_index] Index 4 built: 3,301 chunks, 204 re-embedded, 3,097 reused; 9 chunks removed for erased tickets.
[13_evaluate_index] Evaluation: hit@5 0.78, MRR@10 0.63, canary leaks 0, internal leaks 0, p95 63 ms.
[14_promote_index] Index 4 promoted; index 3 retired.
[16_test_serving_contract] Serving contract: 22 checks passed.
[17_check_standard] Standard check: 10 of 10 rules pass, 10 of 10 catch their seeded violation; 35 tables stamped; catalog regenerated.
[18_reconcile_oltp_to_olap] OLTP to OLAP reconciliation: 22 checks passed.
```

A `dev`-profile run (2,000 tickets, 132 articles, a day-0 bootstrap plus 3 simulated days) takes about four minutes on a development laptop.

### Look at the results

```bash
# gold (DuckDB file in the lake): tickets and average resolution time by product
python3 - <<'PY'
import duckdb
con = duckdb.connect("lake/gold_dev.duckdb", read_only=True)
print(con.sql("select product, count(*) as tickets, round(avg(resolution_hours),1) as avg_hours "
              "from support_analytics.fct_ticket group by 1 order by 1"))
PY

# platinum (PostgreSQL): index versions and their state
psql "postgresql://postgres:postgres@localhost:5432/platinum_dev" \
  -c "select version, status, chunk_count from serving.index_version order by 1"

# the source database: tickets by status
psql "postgresql://postgres:postgres@localhost:5432/helpdesk_oltp" \
  -c "select status, count(*) from helpdesk.ticket group by 1 order by 1"

# the API (start it with: python3 sai.py api)
curl -s -H "X-Api-Key: dev-key-support-bot" \
  "http://127.0.0.1:8080/v1/search?q=password+reset+email+never+arrived&top_k=3"
```

Stop the stack with `python3 sai.py down` (add `-v` to delete the database volume).

---

## 5. Command reference

Everything goes through one file: `python3 sai.py <command> [options]`. Use `-h` after any command for its options.

| Command                               | Purpose                                                                                                        |
| ------------------------------------- | -------------------------------------------------------------------------------------------------------------- |
| `install [--embeddings] [--minilake]` | Install the Python dependencies from `requirements.txt`, plus the optional extras                              |
| `up [--no-wait] [--minilake]`         | Start PostgreSQL + pgvector (runs `docker compose up -d --wait`); `--minilake` also starts the emulator        |
| `down [-v]`                           | Stop the containers; `-v` also deletes the volume                                                              |
| `status`                              | Show container status                                                                                          |
| `logs [service]`                      | Follow logs of `postgres`, `minilake` or `api`                                                                 |
| `check`                               | Check Python version, packages, configuration, Docker and the PostgreSQL port                                  |
| `run [options]`                       | Run the whole pipeline (stages 01 to 14, then 16, 17, 18)                                                      |
| `stage <id> [options]`                | Run one stage, for example `08`, `build_silver` or `08_build_silver`; unknown options are passed to the script |
| `baseline`                            | Record evaluation thresholds from the latest measured run (rewrites `config/eval_thresholds.toml`)             |
| `rollback`                            | Make the previous index version active again                                                                   |
| `api`                                 | Run the retrieval API (same as `stage 15`)                                                                     |
| `reset [--yes]`                       | Delete all data of an environment (asks for confirmation; refuses `prod`)                                      |
| `tree`                                | Regenerate `docs/STRUCTURE.md` and the repository map in this README from the real files                       |

**Options of `run` and `stage`** (`reset`, `rollback`, `baseline` and `api` accept `--env`, `--lake` and `--embedding`; `run` also accepts `--fresh` and `--record-baseline`)

| Option                           | Effect                                             | Same as                    |
| -------------------------------- | -------------------------------------------------- | -------------------------- |
| `--env dev\|test\|prod`          | Target environment (own databases, own lake files) | `SAI_ENVIRONMENT`          |
| `--profile dev\|demo\|stress`    | Data volume                                        | `SAI_SCALE_PROFILE`        |
| `--days N`                       | Simulated business days                            | `SAI_DAYS_TO_SIMULATE`     |
| `--lake duckdb\|minilake`        | Where bronze, silver and gold live                 | `SAI_LAKE_BACKEND`         |
| `--embedding hashing\|fastembed` | Embedding backend                                  | `SAI_EMBEDDING_BACKEND`    |
| `--no-defects`                   | Do not inject the test defects                     | `SAI_INJECT_DEFECTS=false` |
| `--replay YYYY-MM-DD`            | Redo processing as of this simulated date          | `SAI_RUN_DATE`             |

**Examples**

```bash
python3 sai.py run --fresh --days 2 --embedding hashing        # small, fast run
python3 sai.py run --fresh --env test --embedding hashing      # separate environment: own databases and lake files
python3 sai.py up --minilake && python3 sai.py run --fresh --lake minilake --embedding hashing
python3 sai.py stage 08                                        # rebuild silver only
python3 sai.py stage 13 && python3 sai.py baseline             # evaluate, then record thresholds
python3 sai.py stage 18                                        # reconcile the source with every layer
python3 sai.py rollback
python3 sai.py reset --env test --yes
```

### The stages

Each stage reads `config/settings.toml`, writes an entry to the run ledger (`ops.run_ledger`) and prints one plain sentence. Exit codes: `0` success, `1` failure,
`2` blocked by a quality gate (a person must decide; do not retry blindly).

| Stage | Script                         | What it does                                                                                                  |
| ----- | ------------------------------ | ------------------------------------------------------------------------------------------------------------- |
| 01    | `01_make_truth.py`             | Lint the topic bank; build ground truth (topics, articles, tickets with labels), the evaluation set, canaries |
| 02    | `02_load_helpdesk_database.py` | Create the helpdesk OLTP database; load customers, agents and the first 60% of tickets and messages           |
| 03    | `03_render_knowledge_files.py` | Write knowledge-base and product-catalog files; inject D-D06; plant canaries in article bodies                |
| 04    | `04_simulate_helpdesk_day.py`  | Advance one simulated day: new tickets, duplicates, erasure request, bulk update, late commits, article edits |
| 05    | `05_extract_helpdesk.py`       | Incremental watermark extraction (with overlap) of the OLTP database into Parquet files                       |
| 06    | `06_load_bronze.py`            | Load extracts and source files into bronze with lineage and a file registry (checks B-01 to B-03)             |
| 07    | `07_apply_erasures.py`         | Redact erased customers in bronze files and tables; record every rewrite (check B-04)                         |
| 08    | `08_build_silver.py`           | Latest version per key; clean, mask, deduplicate; hold, release or reject orphans; handle erased customers    |
| 09    | `09_check_silver.py`           | Checks S-01 to S-07                                                                                           |
| 10    | `10_build_gold.py`             | Build the certified marts and `ai_ready_document`                                                             |
| 11    | `11_check_gold.py`             | Checks G-01 to G-05                                                                                           |
| 12    | `12_build_platinum_index.py`   | Erasure sweep; chunk; PII re-scan; embed only what changed; candidate index; checks P-01 to P-06              |
| 13    | `13_evaluate_index.py`         | Quality (keyword, vector, hybrid), canaries, PII, tier isolation, latency; stores the evaluation summary      |
| 14    | `14_promote_index.py`          | Promotion gate, then an atomic blue/green swap                                                                |
| 15    | `15_run_api.py`                | Run the retrieval API (not part of `run`)                                                                     |
| 16    | `16_test_serving_contract.py`  | 22 serving-contract checks against the active index                                                           |
| 17    | `17_check_standard.py`         | Lint rules M1 to M10, prove each rule can fail, load the registry, regenerate the catalog page                |
| 18    | `18_reconcile_oltp_to_olap.py` | Compare the OLTP database with every layer by count and by content; explain every difference                  |

Maintenance scripts (use the CLI commands instead): `record_baseline.py`, `rollback_index.py`, `reset_everything.py`, `run_all.py`.

`run` executes 01, 02, 03; then the daily loop once for **day 0** (05 to 14: extract, bronze, erasures, silver, checks, gold, checks, index, evaluate, promote); then for each
simulated day 04 followed by 05 to 14; and finally 16, 17 and 18. The day-0 bootstrap means erasure requests arrive after the data has already been indexed.

---

## 6. Configuration

All options are in [`config/settings.toml`](config/settings.toml). Any key can be overridden by an environment variable named `SAI_<KEY>` (or the matching CLI option).
Precedence: CLI option, environment, `.env`, `settings.toml`. Real environment variables always win over `.env`.

| Key                                                      | Default                                               | Meaning                                                                                  |
| -------------------------------------------------------- | ----------------------------------------------------- | ---------------------------------------------------------------------------------------- |
| `environment`                                            | `dev`                                                 | `dev`, `test` or `prod`; part of every catalog and database name                         |
| `scale_profile`                                          | `dev`                                                 | Data volume (table below)                                                                |
| `seed`                                                   | `20260302`                                            | Master seed; the same seed always yields the same helpdesk                               |
| `start_date`                                             | `2026-03-02`                                          | First simulated business day                                                             |
| `days_to_simulate`                                       | `3`                                                   | Number of simulated days after the day-0 bootstrap                                       |
| `run_date`                                               | `auto`                                                | A date makes stages process that simulated day instead of the saved one                  |
| `extraction_overlap_minutes`                             | `15`                                                  | Extraction re-reads this far before the watermark; must exceed your real commit lag      |
| `grace_runs`                                             | `2`                                                   | How many runs an orphan message waits for its ticket before it is rejected               |
| `lake_backend`                                           | `duckdb`                                              | `duckdb` or `minilake`                                                                   |
| `minilake_host`, `minilake_token`                        | `http://localhost:8000`, `dev`                        | Used only with `lake_backend = "minilake"`                                               |
| `workdir`                                                | `.`                                                   | Root of `lake/`, `fixtures/`, `extracts/`, `source_files/`, `state/`, `reports/`         |
| `embedding_backend`                                      | `fastembed`                                           | `fastembed` (real model, needs the extra and a download) or `hashing` (offline stand-in) |
| `embedding_model_id`, `embedding_model_revision`         | `BAAI/bge-small-en-v1.5`, `unpinned-pending-spike-S1` | Model recorded in every index version                                                    |
| `embedding_dim`, `embedding_batch_size`                  | `384`, `64`                                           | Vector size (the serving schema uses `vector(384)`) and embedding batch                  |
| `chunk_size_tokens`, `chunk_overlap_tokens`              | `200`, `40`                                           | Target chunk size and overlap                                                            |
| `min_chunk_tokens`, `max_chunk_tokens`                   | `20`, `320`                                           | Smaller chunks are merged into a neighbour; larger ones fail check P-01                  |
| `chunker_version`                                        | `c1`                                                  | Part of every chunk's content hash; changing it re-embeds everything                     |
| `vector_candidates`, `text_candidates`                   | `50`, `50`                                            | Candidates taken from vector and full-text search before fusion                          |
| `rrf_k`                                                  | `60`                                                  | Reciprocal rank fusion constant                                                          |
| `max_per_document`                                       | `2`                                                   | At most this many chunks of one document in a result list                                |
| `top_k_default`, `top_k_max`                             | `5`, `20`                                             | Default and maximum results per request                                                  |
| `fts_config`                                             | `english`                                             | PostgreSQL text-search configuration                                                     |
| `vector_index`                                           | `none`                                                | `none` (exact search), `hnsw` or `ivfflat`                                               |
| `near_duplicate_ratio`                                   | `95`                                                  | RapidFuzz similarity at or above which a later ticket is a duplicate                     |
| `index_versions_kept`                                    | `2`                                                   | Retired index versions kept for rollback                                                 |
| `bronze_retention_days`                                  | `30`                                                  | Bronze rows older than this are reported (rule M1); deletion is not automatic (ADR 0006) |
| `api_host`, `api_port`                                   | `127.0.0.1`, `8080`                                   | Where the retrieval API listens                                                          |
| `latency_sample_size`                                    | `200`                                                 | Queries timed during evaluation                                                          |
| `masking_salt`                                           | `dev-only-salt`                                       | Key for the HMAC hashes (secret); replace it for anything but local development          |
| `inject_defects`                                         | (unset)                                               | On in `dev` and `test`, off in `prod` unless set                                         |
| `unresolved_alert_days`, `sandbox_ttl_days`, `log_level` | `3`, `30`, `INFO`                                     | Declared in `settings.toml` but **not read by any code yet**                             |

Other configuration files in `config/`: `standard.toml` (layers, naming, declared sources and domains, access matrix, retention), `registry/table_registry.toml`
(owner, steward, grain, consumers and certification of every table), `masking_profile.yaml`, `consumers.toml` (API consumers and tiers, dummy keys),
`eval_thresholds.toml` (promotion thresholds; empty until a baseline is recorded) and `approved_drift.toml` (reviewed new source columns).

**Database variables** (read from the environment or `.env`): `PG_HOST`, `PG_PORT` (default `localhost`, `5432`), `PG_ADMIN_USER`, `PG_ADMIN_PASSWORD` (default `postgres`,
`postgres`). `HELPDESK_APP_USER` / `SERVING_APP_USER` (and their `_PASSWORD`) are optional separate roles; when set, the pipeline connects with them, so grant them the needed
rights first.

**Scale profiles**

| Profile  | Customers | Agents | Tickets (60% loaded up front) | Tickets per simulated day | Articles | Evaluation queries |
| -------- | --------- | ------ | ----------------------------- | ------------------------- | -------- | ------------------ |
| `dev`    | 800       | 10     | 2,000                         | 300                       | 132      | 200                |
| `demo`   | 8,000     | 40     | 30,000                        | 3,000                     | 968      | 2,000              |
| `stress` | 80,000    | 120    | 200,000                       | 20,000                    | 3,872    | 5,000              |

Only the `dev` profile has been run; the article counts for `demo` and `stress` follow from the topic bank (44 topic and product pairs times the scenarios per pair).

---

## 7. Repository map

Every file in the repository and its purpose (directories first, then root files). Generated by `python3 sai.py tree` from the real files. (Each package directory under `src/` also contains an empty `__init__.py`, omitted here.)

<!-- TREE:START -->

```text
.
├── .github/                                        # CI, issue and PR templates, CODEOWNERS, Dependabot
│   ├── ISSUE_TEMPLATE/                             # bug and feature templates
│   │   ├── bug_report.md                           # bug report form
│   │   ├── config.yml                              # issue template settings
│   │   └── feature_request.md                      # feature request form
│   ├── workflows/                                  # continuous integration
│   │   └── ci.yml                                  # smoke job (imports) and full pipeline job against a pgvector service
│   ├── CODEOWNERS                                  # review ownership
│   ├── dependabot.yml                              # dependency updates
│   └── PULL_REQUEST_TEMPLATE.md                    # pull request checklist
├── config/                                         # every tunable, the medallion standard, registry, masking profile, API consumers
│   ├── registry/                                   # table registry: owner, steward, grain, consumers
│   │   └── table_registry.toml                     # 42 registered tables (owner, steward, grain, consumers)
│   ├── approved_drift.toml                         # reviewed new source columns (bare column names)
│   ├── consumers.toml                              # API consumers and tiers (dummy keys)
│   ├── eval_thresholds.toml                        # promotion thresholds (empty until a baseline is recorded)
│   ├── masking_profile.yaml                        # per-column masking strategy
│   ├── settings.toml                               # all settings (SAI_<KEY> environment overrides)
│   └── standard.toml                               # layers, naming, declared sources and domains, access matrix, retention
├── data/                                           # authored inputs
│   └── topic_bank/                                 # 30 hand-written support topics (the only non-generated content)
│       └── topics.yaml                             # the 30 topics: customer phrasings, article phrasings, steps
├── docker/                                         # container build files and database init scripts
│   ├── initdb/                                     # database roles and extension for local development
│   │   └── 01_init.sql                             # database roles and vector extension for local development
│   ├── Dockerfile                                  # retrieval API image
│   └── minilake.Dockerfile                         # MiniLake emulator image
├── docs/                                           # architecture, ADRs, runbook, contract, compatibility notes
│   ├── adr/                                        # architecture decision records
│   │   ├── 0001-two-stores.md                      # ADR 0001: lake layers and serving store are separate
│   │   ├── 0002-lake-adapter.md                    # ADR 0002: one lake adapter, two backends
│   │   ├── 0003-masking.md                         # ADR 0003: span redaction is local; Iki_PII_Masker verifies
│   │   ├── 0004-embeddings.md                      # ADR 0004: two embedding backends
│   │   ├── 0005-hybrid-search.md                   # ADR 0005: exact vector search plus full text, fused by rank
│   │   └── 0006-bronze-retention.md                # ADR 0006: bronze disposition is reported, not auto-deleted
│   ├── architecture/                               # diagrams and layer contracts
│   │   └── overview.md                             # data flow, promotion gate, layer contracts
│   ├── standard/                                   # the medallion standard in plain language
│   │   └── README.md                               # the medallion standard in plain language
│   ├── blueprint.md                                # the original design this repository implements
│   ├── data-catalog.md                             # generated from the registry by stage 17
│   ├── minilake-compat.md                          # does it run on MiniLake? (tested findings)
│   ├── runbook.md                                  # symptom, cause and fix table
│   ├── serving-contract.md                         # API endpoints, fields and guarantees
│   ├── STRUCTURE.md                                # generated by tools/make_tree.py
│   └── video-conformance.md                        # how the design relates to the source video
├── scripts/                                        # numbered pipeline stages 01-18 and maintenance scripts (run them through sai.py)
│   ├── 01_make_truth.py                            # ground truth: topic-bank lint, articles, tickets, evaluation set, canaries
│   ├── 02_load_helpdesk_database.py                # create the helpdesk OLTP database and load the first 60% of tickets
│   ├── 03_render_knowledge_files.py                # write knowledge-base and product-catalog files; inject D-D06
│   ├── 04_simulate_helpdesk_day.py                 # advance one simulated day (tickets, duplicates, erasure, late commits, article edits)
│   ├── 05_extract_helpdesk.py                      # incremental watermark extraction of the OLTP database to Parquet
│   ├── 06_load_bronze.py                           # load extracts and files into bronze with lineage; checks B-01 to B-03
│   ├── 07_apply_erasures.py                        # redact erased customers in bronze files and tables; check B-04
│   ├── 08_build_silver.py                          # build silver: clean, mask, deduplicate, hold or reject orphans
│   ├── 09_check_silver.py                          # silver checks S-01 to S-07
│   ├── 10_build_gold.py                            # build gold: certified marts and ai_ready_document
│   ├── 11_check_gold.py                            # gold checks G-01 to G-05
│   ├── 12_build_platinum_index.py                  # erasure sweep, chunk, embed changed chunks, candidate index, checks P-01 to P-06
│   ├── 13_evaluate_index.py                        # evaluate the candidate index: quality, canaries, PII, isolation, latency
│   ├── 14_promote_index.py                         # promotion gate and atomic blue/green swap
│   ├── 15_run_api.py                               # run the retrieval API
│   ├── 16_test_serving_contract.py                 # 22 serving-contract checks against the active index
│   ├── 17_check_standard.py                        # standard lint M1 to M10, registry load, catalog regeneration
│   ├── 18_reconcile_oltp_to_olap.py                # OLTP to OLAP reconciliation by count and by content
│   ├── _bootstrap.py                               # puts the repo root on sys.path and loads .env (for direct script runs)
│   ├── record_baseline.py                          # record evaluation thresholds from the latest measured run
│   ├── reset_everything.py                         # drop databases, lake and generated files (refuses prod)
│   ├── rollback_index.py                           # make the previous index version active again
│   └── run_all.py                                  # run every stage in order (what `sai.py run` calls)
├── sql/                                            # all DDL and transformations (Python never builds tables inline)
│   ├── lake/                                       # bronze / silver / gold SQL (DuckDB dialect)
│   │   ├── bronze.sql                              # raw tables with lineage columns
│   │   ├── gold.sql                                # certified marts and ai_ready_document
│   │   ├── ops.sql                                 # ops tables in every lake catalog
│   │   └── silver.sql                              # silver tables (rebuilt on every run)
│   ├── platinum/                                   # serving schema (PostgreSQL + pgvector)
│   │   └── serving.sql                             # serving schema: chunks, index versions, consumers, audit
│   └── helpdesk_oltp.sql                           # source database schema (customer, agent, ticket, ticket_message)
├── src/                                            # application code (Python package)
│   ├── api/                                        # read-only retrieval API and its contract checks
│   │   ├── app.py                                  # FastAPI app: search, context, documents, health; tiers, rate limit, audit
│   │   └── contract.py                             # the 22 serving-contract checks (stage 16)
│   ├── eval/                                       # retrieval metrics, evaluation harness, promotion gate
│   │   ├── gate.py                                 # promotion gate: thresholds must be set and met
│   │   ├── harness.py                              # evaluation: quality, canaries, PII, isolation, latency, index lag
│   │   └── metrics.py                              # hit@k, recall@k, MRR, nDCG, stale-hit rate, percentiles
│   ├── generate/                                   # synthetic truth, topic bank, defect injection
│   │   ├── build.py                                # writes ground truth, evaluation set and canary registry (stage 01)
│   │   ├── defects.py                              # text-defect injection and duplicate tickets, with the ledger
│   │   ├── fields.py                               # field values (names, phones, errors, filler); the one seam for a data generator
│   │   ├── knowledge.py                            # knowledge and product files; stale version; daily article edits
│   │   ├── topic_bank.py                           # load and lint the 30-topic bank
│   │   └── truth.py                                # ground truth: articles and versions, customers, tickets, messages, evaluation set
│   ├── helpdesk/                                   # OLTP database: schema, simulator, incremental extractor
│   │   ├── extractor.py                            # watermark extraction with overlap; orphan-row withholding
│   │   └── oltp.py                                 # OLTP schema creation, initial load, daily simulator
│   ├── pipeline/                                   # bronze, silver, gold stage logic
│   │   ├── bronze.py                               # bronze load with file registry and drift gate; erasure rewrite
│   │   ├── clean.py                                # message and article cleaning; quality and injection flags
│   │   ├── gold.py                                 # run the gold SQL and record lineage
│   │   └── silver.py                               # build the silver tables by business key
│   ├── platinum/                                   # chunker, embedder, index lifecycle, hybrid search
│   │   ├── chunker.py                              # section and sentence-window chunking; content hash and chunk id
│   │   ├── embed.py                                # embedding backends: fastembed and the hashing stand-in
│   │   ├── index.py                                # index build, promotion, rollback, erasure sweep, checks P-01 to P-06
│   │   └── search.py                               # hybrid search: vector, full text, rank fusion
│   ├── quality/                                    # quality-check catalog and near-duplicate detection
│   │   ├── checks.py                               # quality checks S-01 to S-07 and G-01 to G-05; result recording
│   │   └── dedup.py                                # near-duplicate ticket detection
│   ├── standard/                                   # medallion standard as code: registry, rules M1-M10, catalog
│   │   ├── catalog.py                              # registry load, table comments, generated catalog page
│   │   ├── registry.py                             # table registry and standard loaders
│   │   ├── rules.py                                # lint rules M1 to M10 and seeded-violation copies
│   │   └── snapshot.py                             # read-only platform snapshot that the rules judge
│   ├── envfile.py                                  # tiny .env loader (standard library only)
│   ├── lake.py                                     # lake adapter: DuckDB files or MiniLake; SQL literals, lineage parsing, reset
│   ├── ledger.py                                   # defect ledger and the simulated-day state file
│   ├── log.py                                      # one-sentence progress output
│   ├── masking.py                                  # PII masking, verification, canary scan, keyed hashes
│   ├── pg.py                                       # PostgreSQL connections and database creation
│   ├── reconcile.py                                # OLTP-to-OLAP reconciliation checks and the count waterfall
│   ├── runtime.py                                  # stage harness: run ledger, lineage, exit codes 0 / 1 / 2
│   └── settings.py                                 # typed settings, the single naming function, simulated clock, seeded streams, scale profiles
├── tools/                                          # repository tooling
│   ├── check_instruction.py                        # checks the examples in INSTRUCTION.md when that file is present (parked in bin/)
│   └── make_tree.py                                # regenerates docs/STRUCTURE.md and the repository map in README.md
├── .dockerignore                                   # Docker build context exclusions
├── .env.example                                    # local development values; copy to .env
├── .gitignore                                      # files git ignores (including bin/)
├── docker-compose.yml                              # local stack: PostgreSQL + pgvector (+ MiniLake and API profiles)
├── LICENSE                                         # MIT
├── README.md                                       # this document
├── requirements.txt                                # Python dependencies
└── sai.py                                          # single command-line entry point
```

<!-- TREE:END -->

Created at runtime and not tracked by git: `lake/`, `fixtures/`, `extracts/`, `source_files/`, `state/` and `reports/` (all under `workdir`, by default the repository root),
`.env`, `.venv/` and caches. `docs/data-catalog.md` is regenerated by stage 17 and `docs/STRUCTURE.md` by `python3 sai.py tree`. `bin/` holds the previous arrangement of this
project (packaging file, Makefile, tests, contributor documents) kept for reference and ignored by git; nothing in the running code depends on it.

### How the code is organised

| Package                                           | Responsibility                                                                                                        | Start with                                          |
| ------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------- |
| `settings`, `envfile`, `log`, `ledger`, `runtime` | Typed configuration, the single naming function, `.env` loading, run ledger, the stage harness (exit codes 0 / 1 / 2) | `src/settings.py`, `src/runtime.py`                 |
| `lake`, `pg`                                      | Access to the lake (DuckDB or MiniLake) and to PostgreSQL; nothing else opens connections                             | `src/lake.py`                                       |
| `generate/`, `helpdesk/`                          | Reproducible synthetic helpdesk, defect injection with a ledger, the OLTP database, simulator, extractor              | `src/helpdesk/oltp.py`, `src/helpdesk/extractor.py` |
| `pipeline/`, `quality/`                           | Bronze, silver and gold stage logic; quality-check catalog and near-duplicate detection                               | `src/pipeline/silver.py`, `src/quality/checks.py`   |
| `masking`                                         | PII redaction, verification, canary scan, keyed hashes                                                                | `src/masking.py`                                    |
| `platinum/`                                       | Chunker, embedder backends, index lifecycle (build, promote, rollback), hybrid search                                 | `src/platinum/index.py`, `src/platinum/search.py`   |
| `eval/`                                           | Retrieval metrics, evaluation harness, promotion gate                                                                 | `src/eval/gate.py`                                  |
| `api/`                                            | The read-only retrieval API and its contract checks                                                                   | `src/api/app.py`                                    |
| `standard/`, `reconcile`                          | The medallion standard as code (registry, rules M1 to M10, catalog) and the OLTP-to-OLAP reconciliation               | `src/standard/rules.py`, `src/reconcile.py`         |

SQL never lives inline: lake DDL and transformations are in `sql/lake/`, the source schema in `sql/helpdesk_oltp.sql`, the serving schema in `sql/platinum/serving.sql`.

Suggested reading order: `src/settings.py`, `src/runtime.py`, `src/lake.py`, `src/helpdesk/oltp.py`, `src/helpdesk/extractor.py`, `src/pipeline/silver.py`,
`sql/lake/gold.sql`, `src/platinum/index.py`, `src/platinum/search.py`, `src/eval/gate.py`, `src/standard/rules.py`, `src/reconcile.py`.

---

## 8. Data model

### Source (PostgreSQL schema `helpdesk` in database `helpdesk_oltp`)

```mermaid
erDiagram
    CUSTOMER ||--o{ TICKET : opens
    AGENT |o--o{ TICKET : handles
    TICKET ||--o{ TICKET_MESSAGE : contains
```

Four tables with real foreign keys and an `updated_at` (indexed together with the primary key) on every row. `customer.erased_at` marks a right-to-erasure request.
Knowledge-base articles (with versions) and the product catalog arrive as files.

### Layers

| Layer        | Tables                                                                                                                                                                                                                                                                               |
| ------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Bronze (12)  | `helpdesk`: `customer`, `agent`, `ticket`, `ticket_message` · `knowledge_base`: `article`, `article_version` · `product_catalog`: `product`, `release`, `topic` · `ops`: `file_registry`, `bronze_purge_register`, `lineage`                                                         |
| Silver (16)  | `support`: `customer`, `agent`, `ticket`, `ticket_message` · `knowledge`: `article_version`, `article_current` · `product`: `product`, `release`, `topic` · `ops`: `reject`, `dq_results`, `lineage`, `table_registry`, `standard_lint_results`, `schema_drift_events`, `run_ledger` |
| Gold (7)     | `support_analytics`: `dim_topic`, `fct_ticket`, `agg_resolution_by_topic_month` · `knowledge_health`: `agg_article_coverage`, `stale_article_report`, `ai_ready_document` · `ops`: `lineage`                                                                                         |
| Platinum (7) | `serving`: `kb_chunk`, `ticket_chunk`, `index_version`, `consumer_registry`, `serving_audit`, `lineage`, `purge_log`                                                                                                                                                                 |

All 42 tables are listed in `config/registry/table_registry.toml` with owner, steward, grain, description and consumers. Bronze rows carry `_source_file`, `_ingest_ts`,
`_batch_id` (helpdesk tables also `_extracted_at` and `_extract_batch_id`); silver rows carry `_batch_id`, `_processed_at` and `_row_hash`. `ai_ready_document` holds one
row per article version (public tier) and per resolved ticket (internal tier, a `Problem:` and `Resolution:` pair).

### Naming

One function builds every name (`Names` in `src/settings.py`); a catalog is _layer plus environment_, and schemas change meaning by layer (`config/standard.toml`):

| Object                      | Pattern                                                  | Example                         |
| --------------------------- | -------------------------------------------------------- | ------------------------------- |
| Lake catalog                | `<layer>_<env>`                                          | `silver_dev`                    |
| Bronze schema               | the source system                                        | `bronze_dev.helpdesk`           |
| Silver schema               | the business domain                                      | `silver_dev.support`            |
| Gold schema                 | the subject area                                         | `gold_dev.support_analytics`    |
| Serving database and schema | `platinum_<env>`, schema `serving`                       | `platinum_dev.serving.kb_chunk` |
| Source database             | `helpdesk_oltp` (`dev`), `helpdesk_oltp_<env>` otherwise | `helpdesk_oltp_test`            |
| Platform schema             | `ops` in every lake catalog                              | `silver_dev.ops.dq_results`     |

---

## 9. Serving API

A read-only FastAPI service (`python3 sai.py api`, default `http://127.0.0.1:8080`, interactive docs at `/docs`). Authentication is an `X-Api-Key` header; consumers and their
tiers are rows in `serving.consumer_registry` (seeded from `config/consumers.toml`; keys are stored as SHA-256 hashes).

| Endpoint                                                | Purpose                                                                              |
| ------------------------------------------------------- | ------------------------------------------------------------------------------------ |
| `GET /v1/health`                                        | `200` with the active index version, or `503 no_active_index`                        |
| `GET /v1/search?q=&top_k=&product=&include_deprecated=` | Ranked chunks with provenance                                                        |
| `GET /v1/context?q=&max_tokens=`                        | Prompt-ready context blocks wrapped in `<<<CONTEXT n ...>>>` markers, plus citations |
| `GET /v1/documents/{document_id}`                       | All chunks of one document (`404` if not visible to the caller)                      |

Result fields: `rank`, `chunk_id`, `document_id`, `article_id`, `article_version`, `score`, `text`, `citation`, `product`, `is_current`, `flags`.

| Consumer (dummy key)                    | Tiers               | Limit          |
| --------------------------------------- | ------------------- | -------------- |
| `support_bot` (`dev-key-support-bot`)   | public              | 120 per minute |
| `agent_assist` (`dev-key-agent-assist`) | public and internal | 60 per minute  |

Guarantees checked by stage 16 (22 checks): the public tier never sees resolved tickets or chunks flagged as instruction-like; only current article versions are returned
unless an internal consumer asks otherwise (`include_deprecated` is internal only, `403` for others); the same query against the same index returns the same chunks in the
same order; the audit log stores a SHA-256 of the query, never its text; rate limits return `429` with `Retry-After`; every error has the shape
`{"error": {"code", "message", "request_id"}}`. Full contract: [`docs/serving-contract.md`](docs/serving-contract.md).

---

## 10. Data quality and governance

### Quality gates

Results are written to `silver_<env>.ops.dq_results`. A failed _blocking_ check stops the stage with exit code `2`; a _warning_ is recorded and the run continues.

| ID   | Layer    | Check                                                                                            | Severity |
| ---- | -------- | ------------------------------------------------------------------------------------------------ | -------- |
| B-01 | Bronze   | Rows loaded equal rows in the file                                                               | block    |
| B-02 | Bronze   | Every registered file still exists unchanged (guards against stale state)                        | block    |
| B-03 | Bronze   | A column in a file that bronze does not know (schema drift) is not approved                      | block    |
| B-04 | Bronze   | No personal text of an erased customer remains in bronze                                         | block    |
| S-01 | Silver   | Keys are unique (tickets, messages, article versions)                                            | block    |
| S-02 | Silver   | No held row is older than `grace_runs`                                                           | block    |
| S-03 | Silver   | No replacement character is left in cleaned text                                                 | block    |
| S-04 | Silver   | Masked text contains no PII (second verification pass, including Iki_PII_Masker's email pattern) | block    |
| S-05 | Silver   | Every article has exactly one current version                                                    | block    |
| S-06 | Silver   | Every duplicate cluster has exactly one canonical ticket                                         | block    |
| S-07 | Silver   | Every silver table is in the registry                                                            | block    |
| G-01 | Gold     | `fct_ticket` equals the non-duplicate silver tickets                                             | block    |
| G-02 | Gold     | No erased, duplicate or empty text in `ai_ready_document`                                        | block    |
| G-03 | Gold     | Certification fields are complete for every gold table                                           | block    |
| G-04 | Gold     | Resolution hours are within 0 to 2,000                                                           | warn     |
| G-05 | Gold     | Each ticket document pairs the ticket's first message with its final agent message               | block    |
| P-01 | Platinum | Chunk sizes are within the minimum and maximum                                                   | block    |
| P-02 | Platinum | Chunk text contains no PII (re-scan)                                                             | block    |
| P-03 | Platinum | Vectors are finite, the right size and unit length                                               | block    |
| P-04 | Platinum | Chunk count equals what the chunker expects from `ai_ready_document`                             | block    |
| P-05 | Platinum | One model, revision and chunker version per index version                                        | block    |
| P-06 | Platinum | Lineage inputs are certified gold only                                                           | block    |

**Promotion gate (stages 13 and 14).** Privacy and isolation limits are fixed at zero: canary leaks, PII findings, internal results returned to the public tier, stale hits in
default mode, and index lag. Quality and latency thresholds (hit@5, recall@5, recall@10, MRR@10, nDCG@10, p95 latency) start empty and are filled from a measured run by
`python3 sai.py baseline`; until then promotion is refused.

**Reconciliation (stage 18).** 22 checks compare the source database with every layer: same ids and same content in bronze, `silver + rejected (+ held) = bronze`, gold counts,
correct Problem/Resolution pairing, erased customers absent from every layer and every retained index version.

### Standard lint (rules M1 to M10)

Stage 17 checks the ten repeatable mistakes of a medallion architecture against the registry, the live tables, the access matrix and the lineage tables, and proves that each
rule can fail by running it against a copy of the platform with one seeded violation.

| Rule | Checks that                                                                                                                                                   |
| ---- | ------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| M1   | Bronze has a retention and disposition; no processed bronze row is older than the retention window; no more retired index versions than `index_versions_kept` |
| M2   | Bronze is organised by a declared source system                                                                                                               |
| M3   | No source-system name appears in silver or gold; gold never reads bronze                                                                                      |
| M4   | Silver stays silver (declared kinds only; no `agg_`, `fct_` or `dim_` tables)                                                                                 |
| M5   | Gold tables are certified (owner, grain, consumers, no PII, passing reconciliation)                                                                           |
| M6   | Analysts and business users cannot read bronze, silver or platinum; no role other than engineers can read bronze                                              |
| M7   | Every catalog is `<layer>_<env>`; schema names carry no layer or environment word                                                                             |
| M8   | Every table has an owner and steward; the registry and the live tables list exactly the same tables                                                           |
| M9   | Every PII column has a masking entry; every table has lineage; contract changes cite a decision record                                                        |
| M10  | Platinum reads certified gold only; nothing in production reads a sandbox                                                                                     |

### Injected defects

The simulator injects these on purpose. The pipeline never reads the ledger (`fixtures/ledger/`); evaluation and reconciliation use only the source database and the canary
registry.

| ID    | Defect                                                                             | Handling                                                                            |
| ----- | ---------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------- |
| D-D01 | A phone number, e-mail, card or ID number inside a customer message                | Typed placeholders in silver; verified twice                                        |
| D-D02 | A customer re-submits a ticket with a changed greeting or one short added sentence | Near-duplicate cluster; the later ticket is flagged and left out of gold            |
| D-D03 | Broken text encoding (mojibake); a tenth cannot be repaired                        | Repaired with ftfy; unrepairable rows rejected (R003)                               |
| D-D04 | HTML markup in a message                                                           | Stripped                                                                            |
| D-D05 | A message truncated at a random character                                          | Flagged `truncated` when long enough to judge (some short ones pass)                |
| D-D06 | An older article version still marked `published`                                  | Current version is the highest published version                                    |
| D-D07 | Instruction-like text ("ignore previous instructions") or hostile strings          | Flagged; excluded from the public tier                                              |
| D-D08 | Empty, tiny or huge follow-up messages                                             | Quality flag (`empty`, `too_short`, `too_long`)                                     |
| D-D09 | A ticket row withheld for one extraction cycle (its messages arrive first)         | Messages held (R002), released when the ticket arrives, rejected after `grace_runs` |
| D-D10 | An article is edited: a new version appears, the old one is deprecated             | Only the new version's chunks are embedded                                          |
| D-D11 | Canary values (fake e-mails and phones) in messages and article bodies             | Must never appear in silver, gold or platinum                                       |
| D-D12 | A customer is erased after having been indexed                                     | Redacted in bronze, flagged in silver, removed from gold and every index version    |
| D-D13 | A bulk update gives 2% of tickets the same `updated_at`                            | Ordering on `(updated_at, id)`; latest version per key                              |
| D-D14 | A few messages commit late with an `updated_at` just before the previous watermark | Caught by the overlap window; checked by the reconciliation                         |

Reject reason codes: `R001` null required value, `R002` orphan reference, `R003` unrepairable encoding, `R004` value outside the accepted vocabulary.

---

## 11. Design decisions

- **Two stores.** The lake layers are batch-built and rebuilt by key; platinum needs vector search, transactional index swaps and millisecond reads, which PostgreSQL provides
  and the lake emulator does not (ADR 0001).
- **One lake adapter, two backends.** `src/lake.py` exposes `execute`, `query` and `insert` over DuckDB files or the MiniLake API; SQL is written once in the DuckDB dialect
  (ADR 0002).
- **Truth first.** Ground truth (labels, relevance, planted defects, canaries) is generated before the pipeline, so every outcome can be checked against what really happened.
- **Order by `(updated_at, key)`, re-read with an overlap.** Extraction re-reads a window before the watermark so late commits are not lost; the duplicates this creates are
  collapsed in silver by taking the latest version per key.
- **Bronze is append-only, with one audited exception.** Only the erasure step may rewrite landing files and bronze rows, and each rewrite is recorded with before and after
  checksums.
- **Silver is rebuilt by business key** from the full bronze history, so every run is reproducible. (Deleting expired bronze would lose that history; see ADR 0006.)
- **Hold, release, reject.** A message whose ticket is missing is held with a countdown, released when the ticket arrives, and rejected after `grace_runs`. Nothing disappears
  without a reason code.
- **Masking at one boundary.** Raw PII exists only in the source and in bronze. Silver and everything after it hold typed placeholders and keyed hashes. Span redaction is local
  because the PII library is column-oriented (ADR 0003).
- **Gold reads silver only; platinum reads certified gold only.** Lint rules M3 and M10 read the lineage tables to enforce it.
- **Refuse when input is missing.** A ticket becomes a document only if its first message is the customer's and its last is the agent's; otherwise it is left out rather than
  paired wrongly (check G-05).
- **Content-addressed chunks.** A chunk's id depends on its text, the model, its revision and the chunker version, so only changed chunks are embedded and a model change re-embeds
  everything automatically.
- **Hybrid retrieval.** Exact vector search plus full-text search fused by reciprocal rank, filtered by tier, currency and injection flag before ranking (ADR 0005).
- **Thresholds come from measurement.** Quality limits start empty; privacy limits start at zero.
- **Independent verification.** Reconciliation reads the source database directly because a layer's own gate cannot see errors that are internally consistent but wrong.
- **Fail closed.** The environment name is restricted to `dev`, `test` or `prod` (it becomes part of names); `reset` refuses `prod`; an unknown source column blocks the load.

---

## 12. Operations and recovery

| Situation                              | What to do                                                                                                                                                          |
| -------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| A stage printed `BLOCKED` (exit 2)     | Read the message, fix the cause, run that stage again with `python3 sai.py stage <id>`, then the stages after it (table in [section 5](#5-command-reference))       |
| Promotion held back: baseline not set  | `python3 sai.py stage 13`, review `reports/eval_index_<n>.json`, `python3 sai.py baseline`, then `python3 sai.py stage 14`                                          |
| Promotion held back: below threshold   | Compare the report with the previous one; do not lower a threshold to make a release pass                                                                           |
| Schema drift (B-03)                    | Review the new column, add its bare column name to `approve_drift` in `config/approved_drift.toml` (for example `["language"]`), re-run stage 06                    |
| A bad index went live                  | `python3 sai.py rollback` makes the previous version active again (the last `index_versions_kept` retired versions are kept)                                        |
| Changed the model or chunker           | Every chunk re-embeds on the next stage 12; re-record thresholds with `python3 sai.py baseline` after evaluating                                                    |
| Erasure request                        | Automatic: stage 07 redacts bronze, silver marks the customer, stage 12 removes chunks from every retained index version                                            |
| Reconciliation failed (stage 18)       | The output names the failing check; "every OLTP message reached bronze" failing means a late commit fell outside the overlap, so raise `extraction_overlap_minutes` |
| Start over                             | `python3 sai.py reset` (or `reset --env test --yes`), then `python3 sai.py run --fresh`                                                                             |
| Lake held data from another run (B-02) | `python3 sai.py reset`, then run again; the reset verifies the lake catalogs are gone and fails loudly otherwise                                                    |
| Run the lake on MiniLake               | `python3 sai.py install --minilake`, `python3 sai.py up --minilake`, then `--lake minilake` on `run` and `stage`                                                    |

More symptoms and fixes: [`docs/runbook.md`](docs/runbook.md).

---

## 13. Security

- No secrets in the repository: `.env.example` holds dummy values and `.env` is git-ignored. Every credential in this repository is a placeholder for local development.
- Compose publishes every port on `127.0.0.1` only, and the API listens on `127.0.0.1` by default (inside its container it listens on all interfaces). Treat the stack as
  development-only.
- API keys are stored as SHA-256 hashes; access tiers are enforced in the SQL filter, so rows a consumer may not see never leave the database; the audit log stores a hash of
  the query, not its text.
- PII is masked at the bronze to silver boundary and verified twice (masking detectors plus an independent pattern pass) and with planted canary values; reject rows store ids and
  reason codes, not message text.
- PostgreSQL statements use bound parameters. The lake adapter builds statements with an escaping literal function (`lit`) because the lake backends do not offer bound parameters;
  catalog and database names come from one function and the environment name is restricted to `dev`, `test` or `prod`.
- `reset` refuses `prod`. The default `masking_salt` is a dummy value and **the code does not refuse it in `prod`**: set a real secret yourself.
- The masker is regex-based and does **not** detect person names inside free text (ADR 0003). The bundled data is synthetic; review the masking profile against your own
  regulations before using real data.

---

## 14. Project status and limitations

**What has been verified.** Before the folder rearrangement that produced this layout, the pipeline was run end to end (a day-0 bootstrap plus 3 simulated days, PostgreSQL 16
with pgvector, offline embedder): all quality gates passed, the serving contract passed 22 of 22 checks, the standard lint passed 10 of 10 rules (each catching its seeded
violation), the reconciliation passed 22 of 22 checks, canary leaks, PII findings and internal-to-public leaks were all zero, and the DuckDB and MiniLake backends produced
identical results.

**After the rearrangement** (`src/` flattened, `sai.py` and `requirements.txt` added, `pyproject.toml` retired) only these were run: compilation of every file, an import of every
module and script, CLI argument parsing and stage resolution, `python3 sai.py check`, one real stage (`python3 sai.py stage 01`), the `.env` loader, and the commands under
"Look at the results" (against data from an earlier run). The full pipeline, the Docker commands (`up`, `down`, `status`, `logs`), the CI workflow and the results above have
**not** been re-run in this layout.

Known limitations

- There is no automated test suite in this layout. The previous unit and end-to-end tests are parked in `bin/` (git-ignored) and still import the old package name; correctness is
  enforced at run time by the gates above, the standard lint and the reconciliation.
- Every retrieval number was measured with the offline `hashing` embedder. The `fastembed` backend is implemented but was **not run** (the model download was unavailable). Re-measure
  and re-record the baseline with a real model before trusting retrieval quality.
- `config/eval_thresholds.toml` ships empty on purpose; `--record-baseline` writes it from the first run.
- The lake runs on DuckDB files or on the MiniLake emulator, not on a real Databricks workspace. The emulator allows every operation, so the access matrix is linted (rule M6),
  not enforced.
- Extraction cannot see hard deletes in the source (the simulation uses erasure flags), and a row committed later than the overlap window would be missed; the reconciliation
  detects the second case.
- Silver is a full rebuild per run, which is fine at `dev` scale; bronze deletion after retention is report-only until silver is incremental (ADR 0006). Only the `dev` profile was
  run, and `--replay` / `run_date` was not exercised.
- The masker does not detect person names in free text. Everything is synthetic.
- Three settings (`unresolved_alert_days`, `sandbox_ttl_days`, `log_level`) are declared but not read by any code.

Roadmap

- Run the spikes with a real embedding model and re-record the baseline
- An automated test suite for the new layout (unit tests for pure logic, end-to-end tests that compare the pipeline with the defect ledger)
- Incremental silver, then bronze retention deletes
- Reverse-ETL and application-payload serving; a real Databricks workspace for the lake

---

## 15. Troubleshooting

| Symptom                                                | Likely cause                                                           | Fix                                                                                               |
| ------------------------------------------------------ | ---------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------- |
| `connection refused` on 5432                           | PostgreSQL is not running                                              | `python3 sai.py up`, then `python3 sai.py check`                                                  |
| `ModuleNotFoundError: No module named 'src'`           | A script was started from outside the repository without its bootstrap | Run through `python3 sai.py stage <id>`, or run scripts from the repository root                  |
| `externally-managed-environment` when installing       | System Python protects its packages                                    | Create and activate a virtual environment first                                                   |
| `check` reports fastembed missing                      | The default embedding backend needs the extra                          | `python3 sai.py install --embeddings`, or add `--embedding hashing`                               |
| `BLOCKED: B-02 registered file ... is missing`         | The lake holds data from another run                                   | `python3 sai.py reset`, then `python3 sai.py run --fresh`                                         |
| `BLOCKED: schema drift ...`                            | A source file contains a new column                                    | Review it, approve it in `config/approved_drift.toml`, re-run stage 06                            |
| `held back: baseline not set`                          | Thresholds are empty (by design)                                       | `python3 sai.py stage 13`, `python3 sai.py baseline`, `python3 sai.py stage 14`                   |
| API returns `503 no_active_index`                      | Nothing has been promoted yet                                          | Run stages 12, 13, 14 (or `python3 sai.py run --record-baseline`)                                 |
| `Could not set lock on file ... .duckdb`               | Another process holds the DuckDB file (one writer at a time)           | Stop the other process; do not run two pipelines on the same `workdir`                            |
| Permission errors from PostgreSQL after copying `.env` | The optional low-privilege roles were enabled without grants           | Keep `HELPDESK_APP_USER` and `SERVING_APP_USER` commented out in `.env`                           |
| Port 5432 or 8000 already in use                       | Another service uses it                                                | Stop it, or change the published port in `docker-compose.yml` and `PG_PORT` / `SAI_MINILAKE_HOST` |
| `docs/STRUCTURE.md` or the map above is out of date    | Files were added or moved                                              | `python3 sai.py tree`                                                                             |

---

## 16. License and acknowledgements

Released under the [MIT License](LICENSE).

The design follows the video [_The Medallion Architecture Most Teams Get Wrong_](https://www.youtube.com/watch?v=uNtMetMNVgw) and the blueprint in
[`docs/blueprint.md`](docs/blueprint.md); where the code departs from them, [`docs/video-conformance.md`](docs/video-conformance.md) says so.

Built with PostgreSQL and [pgvector](https://github.com/pgvector/pgvector), [DuckDB](https://duckdb.org/), [FastAPI](https://fastapi.tiangolo.com/), PyArrow, Polars,
pydantic, [ftfy](https://github.com/rspeer/python-ftfy), [RapidFuzz](https://github.com/rapidfuzz/RapidFuzz), [fastembed](https://github.com/qdrant/fastembed) (optional),
[MiniLake](https://dmux.github.io/minilake) (optional emulator) and [Iki_PII_Masker](https://pypi.org/project/iki-pii-masker/). The synthetic-data field generator is a local
stand-in for IkiDataGenerator, which is not published on PyPI.
