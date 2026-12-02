## What and why
<!-- One or two sentences. Link the issue if there is one. -->

## Checklist
- [ ] `make test-fast` passes; `make test` passes if I touched a pipeline stage, SQL or the API
- [ ] New or changed table is in `config/registry/table_registry.toml` (owner, steward, grain, consumers)
- [ ] Catalog, schema and table names come from `settings.Names`, not typed by hand
- [ ] No real credentials, personal data or customer text anywhere in the diff
- [ ] If retrieval quality could change: I re-ran `13_evaluate_index.py` and did not lower a threshold to pass
- [ ] Docs updated (README, `docs/`, ADR if it is a design decision)
