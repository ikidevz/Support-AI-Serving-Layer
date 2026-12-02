# Runbook
| Symptom | Likely cause | What to do |
|---|---|---|
| `connection refused` on port 5432 | Postgres not running | `python3 sai.py up`, then `python3 sai.py check` |
| `BLOCKED: schema drift ...` (06) | a source added a field | review it, then add it to `config/approved_drift.toml` |
| `BLOCKED: S-04 ...` / `P-02 ...` | PII reached masked text | do not promote; fix `src/masking.py`, rebuild from stage 08 (`python3 sai.py stage 08`) |
| `held back: baseline not set` (14) | thresholds empty | run `python3 sai.py stage 13`, then `python3 sai.py baseline` once (re-record after a model change) |
| `held back: ... below ...` (14) | quality regression | compare `reports/eval_index_<n>.json`; do not lower thresholds to pass |
| API `503 no_active_index` | nothing promoted yet | run 12, 13, 14 |
| Bad index went live | - | `python3 sai.py rollback` (the previous version is kept) |
| Counts differ extracting (05) | watermark or overlap | see `state/watermarks.json`; overlap is `extraction_overlap_minutes` |
| MiniLake statement fails | MiniLake not running / wrong host | `curl localhost:8000/_minilake/health`; set `SAI_MINILAKE_HOST` |
| M1 fails: "past retention" | bronze older than `bronze_retention_days` | see ADR 0006 before enabling deletion |
| `BLOCKED: B-02 registered file ... is missing` (06) | lake holds data from another run (incomplete reset) | `python3 sai.py reset`, then `python3 sai.py run --fresh` |
| `BLOCKED: ... reconciliation check(s) failed` (18) | something was lost, altered or mis-paired between OLTP and a layer | the output names the check; "messages: every OLTP message reached bronze" failing means a late commit fell outside the extraction overlap |
| `reset incomplete: lake catalogs still exist` | MiniLake could not delete a catalog | check the MiniLake log, retry; do not continue on a dirty lake |
