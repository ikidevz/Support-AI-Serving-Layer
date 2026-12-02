# Data catalog

Generated from `config/registry/table_registry.toml` (environment `test`). Do not edit by hand.

## Bronze

| Table | Kind | Owner | Steward | Grain | Consumers | Certification |
|---|---|---|---|---|---|---|
| `bronze_test.helpdesk.customer` | raw | data_engineer | support_steward | One extracted version of one customer row | data_engineer | n/a |
| `bronze_test.helpdesk.agent` | raw | data_engineer | support_steward | One extracted version of one agent row | data_engineer | n/a |
| `bronze_test.helpdesk.ticket` | raw | data_engineer | support_steward | One extracted version of one ticket row | data_engineer | n/a |
| `bronze_test.helpdesk.ticket_message` | raw | data_engineer | support_steward | One extracted version of one message row | data_engineer | n/a |
| `bronze_test.knowledge_base.article` | raw | data_engineer | knowledge_steward | One article row as delivered | data_engineer | n/a |
| `bronze_test.knowledge_base.article_version` | raw | data_engineer | knowledge_steward | One article version row as delivered | data_engineer | n/a |
| `bronze_test.product_catalog.product` | raw | data_engineer | knowledge_steward | One product row as delivered | data_engineer | n/a |
| `bronze_test.product_catalog.release` | raw | data_engineer | knowledge_steward | One release row as delivered | data_engineer | n/a |
| `bronze_test.product_catalog.topic` | raw | data_engineer | knowledge_steward | One support topic row as delivered | data_engineer | n/a |
| `bronze_test.ops.file_registry` | reference | data_engineer | support_steward | One loaded source file | data_engineer | n/a |
| `bronze_test.ops.bronze_purge_register` | reference | data_engineer | support_steward | One redaction of one bronze file | data_engineer | n/a |
| `bronze_test.ops.lineage` | reference | data_engineer | support_steward | One script run and output table | data_engineer | n/a |

## Silver

| Table | Kind | Owner | Steward | Grain | Consumers | Certification |
|---|---|---|---|---|---|---|
| `silver_test.support.customer` | entity | data_engineer | support_steward | One customer reference (hashed key) | analytics_engineer, data_scientist | n/a |
| `silver_test.support.agent` | entity | data_engineer | support_steward | One agent | analytics_engineer, data_scientist | n/a |
| `silver_test.support.ticket` | entity | data_engineer | support_steward | One canonical or duplicate-flagged ticket | analytics_engineer, data_scientist | n/a |
| `silver_test.support.ticket_message` | entity | data_engineer | support_steward | One cleaned message | analytics_engineer, data_scientist | n/a |
| `silver_test.knowledge.article_version` | entity | data_engineer | knowledge_steward | One article version | analytics_engineer, data_scientist | n/a |
| `silver_test.knowledge.article_current` | entity | data_engineer | knowledge_steward | One article (its current version) | analytics_engineer | n/a |
| `silver_test.product.product` | reference | data_engineer | knowledge_steward | One product | analytics_engineer | n/a |
| `silver_test.product.release` | reference | data_engineer | knowledge_steward | One release | analytics_engineer | n/a |
| `silver_test.product.topic` | reference | data_engineer | knowledge_steward | One support topic | analytics_engineer | n/a |
| `silver_test.ops.reject` | reject | data_engineer | support_steward | One rejected or held row | data_engineer | n/a |
| `silver_test.ops.dq_results` | reference | data_engineer | support_steward | One data-quality check result | data_engineer | n/a |
| `silver_test.ops.lineage` | reference | data_engineer | support_steward | One script run and output table | data_engineer | n/a |
| `silver_test.ops.table_registry` | reference | data_engineer | support_steward | One registered table | data_engineer | n/a |
| `silver_test.ops.standard_lint_results` | reference | data_engineer | support_steward | One lint rule result | data_engineer | n/a |
| `silver_test.ops.schema_drift_events` | reference | data_engineer | support_steward | One schema drift event | data_engineer | n/a |
| `silver_test.ops.run_ledger` | reference | data_engineer | support_steward | One script run | data_engineer | n/a |

## Gold

| Table | Kind | Owner | Steward | Grain | Consumers | Certification |
|---|---|---|---|---|---|---|
| `gold_test.support_analytics.dim_topic` | dim | analytics_engineer | support_steward | One support topic | analyst, business_user | certified |
| `gold_test.support_analytics.fct_ticket` | fct | analytics_engineer | support_steward | One non-duplicate ticket | analyst, business_user | certified |
| `gold_test.support_analytics.agg_resolution_by_topic_month` | agg | analytics_engineer | support_steward | One topic and month | analyst, business_user | certified |
| `gold_test.knowledge_health.agg_article_coverage` | agg | analytics_engineer | knowledge_steward | One topic and product | analyst, business_user | certified |
| `gold_test.knowledge_health.stale_article_report` | agg | analytics_engineer | knowledge_steward | One article version that is not current | analyst, business_user | certified |
| `gold_test.knowledge_health.ai_ready_document` | reference | analytics_engineer | knowledge_steward | One document version (article version or resolved ticket) | analyst, business_user, data_engineer | certified |
| `gold_test.ops.lineage` | reference | analytics_engineer | support_steward | One script run and output table | analytics_engineer | n/a |

## Platinum

| Table | Kind | Owner | Steward | Grain | Consumers | Certification |
|---|---|---|---|---|---|---|
| `platinum_test.serving.kb_chunk` | serving | data_engineer | knowledge_steward | One chunk of one document in one index version | support_bot, agent_assist | certified |
| `platinum_test.serving.ticket_chunk` | serving | data_engineer | knowledge_steward | One chunk of one document in one index version | agent_assist | certified |
| `platinum_test.serving.index_version` | reference | data_engineer | knowledge_steward | One index version | data_engineer | n/a |
| `platinum_test.serving.consumer_registry` | reference | data_engineer | knowledge_steward | One registered consumer | data_engineer | n/a |
| `platinum_test.serving.serving_audit` | reference | data_engineer | knowledge_steward | One API request | data_engineer | n/a |
| `platinum_test.serving.lineage` | reference | data_engineer | knowledge_steward | One script run and output table | data_engineer | n/a |
| `platinum_test.serving.purge_log` | reference | data_engineer | knowledge_steward | One erasure sweep of the serving index | data_engineer | n/a |
