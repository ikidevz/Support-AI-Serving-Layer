"""Regenerate docs/STRUCTURE.md and the repository tree inside README.md from the real files.
Annotations come from each file's own first line (module docstring, SQL comment or heading), so they cannot drift.
Run: python tools/make_tree.py   (or: make tree)"""
from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP = {"__pycache__", ".git", ".ruff_cache", ".pytest_cache", ".venv", "build", "dist", "bin"}   # bin/ = previous arrangement, git-ignored
SKIP_SUFFIX = {".pyc", ".duckdb", ".zip"}
DIR_NOTES = {
    ".github": "CI, issue and PR templates, CODEOWNERS, Dependabot",
    ".github/workflows": "continuous integration",
    ".github/ISSUE_TEMPLATE": "bug and feature templates",
    "config": "every tunable, the medallion standard, registry, masking profile, API consumers",
    "config/registry": "table registry: owner, steward, grain, consumers",
    "data": "authored inputs",
    "data/topic_bank": "30 hand-written support topics (the only non-generated content)",
    "docker": "container build files and database init scripts",
    "docker/initdb": "database roles and extension for local development",
    "docs": "architecture, ADRs, runbook, contract, compatibility notes",
    "docs/adr": "architecture decision records",
    "docs/architecture": "diagrams and layer contracts",
    "docs/standard": "the medallion standard in plain language",
    "scripts": "numbered pipeline stages 01-18 and maintenance scripts (run them through sai.py)",
    "sql": "all DDL and transformations (Python never builds tables inline)",
    "sql/lake": "bronze / silver / gold SQL (DuckDB dialect)",
    "sql/platinum": "serving schema (PostgreSQL + pgvector)",
    "src": "application code (Python package)",
    "src/api": "read-only retrieval API and its contract checks",
    "src/eval": "retrieval metrics, evaluation harness, promotion gate",
    "src/generate": "synthetic truth, topic bank, defect injection",
    "src/helpdesk": "OLTP database: schema, simulator, incremental extractor",
    "src/pipeline": "bronze, silver, gold stage logic",
    "src/platinum": "chunker, embedder, index lifecycle, hybrid search",
    "src/quality": "quality-check catalog and near-duplicate detection",
    "src/standard": "medallion standard as code: registry, rules M1-M10, catalog",
    "tools": "repository tooling",
}
PATH_NOTES = {
    # stages
    "scripts/01_make_truth.py": "ground truth: topic-bank lint, articles, tickets, evaluation set, canaries",
    "scripts/02_load_helpdesk_database.py": "create the helpdesk OLTP database and load the first 60% of tickets",
    "scripts/03_render_knowledge_files.py": "write knowledge-base and product-catalog files; inject D-D06",
    "scripts/04_simulate_helpdesk_day.py": "advance one simulated day (tickets, duplicates, erasure, late commits, article edits)",
    "scripts/05_extract_helpdesk.py": "incremental watermark extraction of the OLTP database to Parquet",
    "scripts/06_load_bronze.py": "load extracts and files into bronze with lineage; checks B-01 to B-03",
    "scripts/07_apply_erasures.py": "redact erased customers in bronze files and tables; check B-04",
    "scripts/08_build_silver.py": "build silver: clean, mask, deduplicate, hold or reject orphans",
    "scripts/09_check_silver.py": "silver checks S-01 to S-07",
    "scripts/10_build_gold.py": "build gold: certified marts and ai_ready_document",
    "scripts/11_check_gold.py": "gold checks G-01 to G-05",
    "scripts/12_build_platinum_index.py": "erasure sweep, chunk, embed changed chunks, candidate index, checks P-01 to P-06",
    "scripts/13_evaluate_index.py": "evaluate the candidate index: quality, canaries, PII, isolation, latency",
    "scripts/14_promote_index.py": "promotion gate and atomic blue/green swap",
    "scripts/15_run_api.py": "run the retrieval API",
    "scripts/16_test_serving_contract.py": "22 serving-contract checks against the active index",
    "scripts/17_check_standard.py": "standard lint M1 to M10, registry load, catalog regeneration",
    "scripts/18_reconcile_oltp_to_olap.py": "OLTP to OLAP reconciliation by count and by content",
    "scripts/_bootstrap.py": "puts the repo root on sys.path and loads .env (for direct script runs)",
    "scripts/record_baseline.py": "record evaluation thresholds from the latest measured run",
    "scripts/reset_everything.py": "drop databases, lake and generated files (refuses prod)",
    "scripts/rollback_index.py": "make the previous index version active again",
    "scripts/run_all.py": "run every stage in order (what `sai.py run` calls)",
    # application code
    "src/envfile.py": "tiny .env loader (standard library only)",
    "src/lake.py": "lake adapter: DuckDB files or MiniLake; SQL literals, lineage parsing, reset",
    "src/ledger.py": "defect ledger and the simulated-day state file",
    "src/log.py": "one-sentence progress output",
    "src/masking.py": "PII masking, verification, canary scan, keyed hashes",
    "src/pg.py": "PostgreSQL connections and database creation",
    "src/reconcile.py": "OLTP-to-OLAP reconciliation checks and the count waterfall",
    "src/runtime.py": "stage harness: run ledger, lineage, exit codes 0 / 1 / 2",
    "src/settings.py": "typed settings, the single naming function, simulated clock, seeded streams, scale profiles",
    "src/api/app.py": "FastAPI app: search, context, documents, health; tiers, rate limit, audit",
    "src/api/contract.py": "the 22 serving-contract checks (stage 16)",
    "src/eval/gate.py": "promotion gate: thresholds must be set and met",
    "src/eval/harness.py": "evaluation: quality, canaries, PII, isolation, latency, index lag",
    "src/eval/metrics.py": "hit@k, recall@k, MRR, nDCG, stale-hit rate, percentiles",
    "src/generate/build.py": "writes ground truth, evaluation set and canary registry (stage 01)",
    "src/generate/defects.py": "text-defect injection and duplicate tickets, with the ledger",
    "src/generate/fields.py": "field values (names, phones, errors, filler); the one seam for a data generator",
    "src/generate/knowledge.py": "knowledge and product files; stale version; daily article edits",
    "src/generate/topic_bank.py": "load and lint the 30-topic bank",
    "src/generate/truth.py": "ground truth: articles and versions, customers, tickets, messages, evaluation set",
    "src/helpdesk/extractor.py": "watermark extraction with overlap; orphan-row withholding",
    "src/helpdesk/oltp.py": "OLTP schema creation, initial load, daily simulator",
    "src/pipeline/bronze.py": "bronze load with file registry and drift gate; erasure rewrite",
    "src/pipeline/clean.py": "message and article cleaning; quality and injection flags",
    "src/pipeline/gold.py": "run the gold SQL and record lineage",
    "src/pipeline/silver.py": "build the silver tables by business key",
    "src/platinum/chunker.py": "section and sentence-window chunking; content hash and chunk id",
    "src/platinum/embed.py": "embedding backends: fastembed and the hashing stand-in",
    "src/platinum/index.py": "index build, promotion, rollback, erasure sweep, checks P-01 to P-06",
    "src/platinum/search.py": "hybrid search: vector, full text, rank fusion",
    "src/quality/checks.py": "quality checks S-01 to S-07 and G-01 to G-05; result recording",
    "src/quality/dedup.py": "near-duplicate ticket detection",
    "src/standard/catalog.py": "registry load, table comments, generated catalog page",
    "src/standard/registry.py": "table registry and standard loaders",
    "src/standard/rules.py": "lint rules M1 to M10 and seeded-violation copies",
    "src/standard/snapshot.py": "read-only platform snapshot that the rules judge",
    # sql
    "sql/helpdesk_oltp.sql": "source database schema (customer, agent, ticket, ticket_message)",
    "sql/lake/bronze.sql": "raw tables with lineage columns",
    "sql/lake/gold.sql": "certified marts and ai_ready_document",
    "sql/lake/ops.sql": "ops tables in every lake catalog",
    "sql/lake/silver.sql": "silver tables (rebuilt on every run)",
    "sql/platinum/serving.sql": "serving schema: chunks, index versions, consumers, audit",
    # docs
    "docs/STRUCTURE.md": "generated by tools/make_tree.py",
    "docs/adr/0001-two-stores.md": "ADR 0001: lake layers and serving store are separate",
    "docs/adr/0002-lake-adapter.md": "ADR 0002: one lake adapter, two backends",
    "docs/adr/0003-masking.md": "ADR 0003: span redaction is local; Iki_PII_Masker verifies",
    "docs/adr/0004-embeddings.md": "ADR 0004: two embedding backends",
    "docs/adr/0005-hybrid-search.md": "ADR 0005: exact vector search plus full text, fused by rank",
    "docs/adr/0006-bronze-retention.md": "ADR 0006: bronze disposition is reported, not auto-deleted",
    "docs/architecture/overview.md": "data flow, promotion gate, layer contracts",
    "docs/blueprint.md": "the original design this repository implements",
    "docs/data-catalog.md": "generated from the registry by stage 17",
    "docs/minilake-compat.md": "does it run on MiniLake? (tested findings)",
    "docs/runbook.md": "symptom, cause and fix table",
    "docs/serving-contract.md": "API endpoints, fields and guarantees",
    "docs/standard/README.md": "the medallion standard in plain language",
    "docs/video-conformance.md": "how the design relates to the source video",
    # root, github, docker, tools
    "README.md": "this document",
    "sai.py": "single command-line entry point",
    "requirements.txt": "Python dependencies",
    "docker-compose.yml": "local stack: PostgreSQL + pgvector (+ MiniLake and API profiles)",
    ".dockerignore": "Docker build context exclusions",
    ".env.example": "local development values; copy to .env",
    ".gitignore": "files git ignores (including bin/)",
    ".github/CODEOWNERS": "review ownership",
    ".github/dependabot.yml": "dependency updates",
    ".github/PULL_REQUEST_TEMPLATE.md": "pull request checklist",
    ".github/ISSUE_TEMPLATE/bug_report.md": "bug report form",
    ".github/ISSUE_TEMPLATE/feature_request.md": "feature request form",
    ".github/ISSUE_TEMPLATE/config.yml": "issue template settings",
    ".github/workflows/ci.yml": "smoke job (imports) and full pipeline job against a pgvector service",
    "docker/Dockerfile": "retrieval API image",
    "docker/minilake.Dockerfile": "MiniLake emulator image",
    "docker/initdb/01_init.sql": "database roles and vector extension for local development",
    "tools/make_tree.py": "regenerates docs/STRUCTURE.md and the repository map in README.md",
    "tools/check_instruction.py": "checks the examples in INSTRUCTION.md when that file is present (parked in bin/)",
    "config/approved_drift.toml": "reviewed new source columns (bare column names)",
    "config/consumers.toml": "API consumers and tiers (dummy keys)",
    "config/eval_thresholds.toml": "promotion thresholds (empty until a baseline is recorded)",
    "config/masking_profile.yaml": "per-column masking strategy",
    "config/settings.toml": "all settings (SAI_<KEY> environment overrides)",
    "config/standard.toml": "layers, naming, declared sources and domains, access matrix, retention",
    "data/topic_bank/topics.yaml": "the 30 topics: customer phrasings, article phrasings, steps",
}
HIDE = {"__init__.py"}      # empty package markers; mentioned in the README instead

FILE_NOTES = {
    "README.md": "this document", "sai.py": "single command-line entry point", "requirements.txt": "Python dependencies", ".dockerignore": "Docker build context exclusions", "envfile.py": "tiny .env loader (standard library only)", "INSTRUCTION.md": "learn-by-building guide (phases 0-17, verified examples)", "check_instruction.py": "runs and verifies every example in INSTRUCTION.md", "LICENSE": "MIT", "CHANGELOG.md": "release notes", "CONTRIBUTING.md": "how to work on this repo",
    "SECURITY.md": "security policy", "CODE_OF_CONDUCT.md": "conduct", "Makefile": "common commands",
    "pyproject.toml": "package metadata and dependencies", ".env.example": "dummy local credentials",
    ".gitignore": "", ".gitattributes": "", ".editorconfig": "", ".pre-commit-config.yaml": "gitleaks and ruff hooks",
    "CODEOWNERS": "review ownership", "dependabot.yml": "dependency updates", "ci.yml": "smoke job (imports) and full pipeline job against a pgvector service",
    "docker-compose.yml": "local stack: PostgreSQL + pgvector (+ MiniLake and API profiles)", "Dockerfile": "API image", "minilake.Dockerfile": "MiniLake emulator image",
    "01_init.sql": "roles and vector extension", "topics.yaml": "topic bank", "settings.toml": "all settings (SAI_<KEY> env overrides)",
    "standard.toml": "layers, naming, access matrix, retention", "eval_thresholds.toml": "promotion thresholds (empty until a baseline is recorded)",
    "consumers.toml": "API consumers and tiers (dummy keys)", "masking_profile.yaml": "per-column masking strategy",
    "approved_drift.toml": "accepted schema drift", "table_registry.toml": "registered tables", "data-catalog.md": "generated from the registry",
    "STRUCTURE.md": "generated by tools/make_tree.py", "blueprint.md": "the original design this repo implements",
    "_bootstrap.py": "puts the repo root on sys.path and loads .env (for direct script runs)", "__init__.py": "", "conftest.py": "shared fixtures (runs the full pipeline once)",
}


def first_line(p: Path) -> str:
    try:
        text = p.read_text(errors="ignore")
    except Exception:
        return ""
    if p.suffix == ".py":
        try:
            doc = ast.get_docstring(ast.parse(text)) or ""
        except SyntaxError:
            return ""
        if not doc:
            return ""
        s = re.split(r"(?<=\.)\s", doc.strip().replace("\n", " "), maxsplit=1)[0]
        s = re.sub(r"\s*\(blueprint[^)]*\)", "", re.sub(r"^\d\d:\s*", "", s)).rstrip(":")
        return s if len(s) <= 78 else s[:77].rsplit(" ", 1)[0] + "..."
    if p.suffix == ".sql":
        for ln in text.splitlines():
            if ln.startswith("--"):
                return ln.lstrip("- ").strip()[:78]
        return ""
    if p.suffix == ".md":
        for ln in text.splitlines():
            if ln.startswith("#"):
                return ln.lstrip("# ").strip()[:78]
    return ""


def note(p: Path) -> str:
    rel = p.relative_to(ROOT).as_posix()
    if rel in PATH_NOTES:
        return PATH_NOTES[rel]
    if p.name == "table_registry.toml":
        return f"{p.read_text().count('[[table]]')} registered tables (owner, steward, grain, consumers)"
    if p.is_dir():
        return DIR_NOTES.get(rel, "")
    return FILE_NOTES.get(p.name) if p.name in FILE_NOTES else first_line(p)


def walk(d: Path, prefix: str, out: list[str], width: int) -> None:
    kids = sorted([k for k in d.iterdir() if k.name not in SKIP and k.name not in HIDE and k.suffix not in SKIP_SUFFIX],
                  key=lambda k: (not k.is_dir(), k.name.lower()))
    for i, k in enumerate(kids):
        last = i == len(kids) - 1
        name = k.name + ("/" if k.is_dir() else "")
        line = f"{prefix}{'└── ' if last else '├── '}{name}"
        n = note(k)
        out.append(f"{line.ljust(width)}  # {n}" if n else line)
        if k.is_dir():
            walk(k, prefix + ("    " if last else "│   "), out, width)


def build() -> tuple[str, dict]:
    lines: list[str] = ["."]
    walk(ROOT, "", lines, 50)
    files = [p for p in ROOT.rglob("*") if p.is_file() and not (set(p.relative_to(ROOT).parts) & SKIP) and p.suffix not in SKIP_SUFFIX]
    py = [p for p in files if p.suffix == ".py"]
    stats = {"files": len(files), "python_files": len(py), "python_loc": sum(len(p.read_text().splitlines()) for p in py),
             "sql_files": sum(1 for p in files if p.suffix == ".sql"),
             "sql_loc": sum(len(p.read_text().splitlines()) for p in files if p.suffix == ".sql"),
             "tests": sum(len(re.findall(r"^def test_", p.read_text(), re.M)) for p in py if "tests" in p.parts),
             "adrs": len(list((ROOT / "docs" / "adr").glob("0*.md"))), "scripts": len(list((ROOT / "scripts").glob("[0-9]*.py")))}
    return "\n".join(lines), stats


def main() -> None:
    tree, stats = build()
    (ROOT / "docs" / "STRUCTURE.md").write_text(
        "# Repository structure\n\nGenerated by `tools/make_tree.py` from the real files. Do not edit by hand.\n\n"
        f"{stats['files']} files, {stats['python_files']} Python modules ({stats['python_loc']:,} lines), "
        f"{stats['sql_files']} SQL files ({stats['sql_loc']} lines), {stats['adrs']} ADRs.\n\n```text\n{tree}\n```\n")
    readme = ROOT / "README.md"
    text = readme.read_text()
    block = f"<!-- TREE:START -->\n```text\n{tree}\n```\n<!-- TREE:END -->"
    if "<!-- TREE:START -->" in text:
        text = re.sub(r"<!-- TREE:START -->.*?<!-- TREE:END -->", lambda m: block, text, flags=re.S)
        readme.write_text(text)
    print(f"{stats}")


if __name__ == "__main__":
    main()
