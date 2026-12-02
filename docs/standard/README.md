# The medallion standard (from the video), as used here
- **Catalog** = layer + environment: `bronze_dev`, `silver_prod`, `platinum_test` (rule M7). Names are built in one function, `settings.Names`.
- **Schema**: bronze = source system (`helpdesk`, `knowledge_base`, `product_catalog`); silver/gold = business domain or subject area; platinum = `serving`. `ops` holds platform tables in every lake catalog.
- **Layers**: bronze controlled raw intake with lineage; silver standardized, deduplicated, masked, reusable; gold certified data products; platinum system/AI-facing serving contracts.
- **Ownership** and **access**: `config/registry/table_registry.toml` and `[access.*]` in `config/standard.toml`; linted by M6 and M8.
- **Governance as default behavior**: naming, registry, masking profile, lineage, quality checks and lint all run in the pipeline (script 17), not in a deck.
- **Sandboxes**: `sandbox_<env>.experiments`, never read by production lineage (rule M10); TTL `sandbox_ttl_days`.
- **Rules M1-M10** map to the video's ten repeatable mistakes; `standard/rules.broken_copies` seeds one violation per rule to prove each rule can fail.
