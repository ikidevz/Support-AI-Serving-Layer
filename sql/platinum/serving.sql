-- Platinum serving schema (blueprint 8.4). PostgreSQL + pgvector.
CREATE EXTENSION IF NOT EXISTS vector;
CREATE SCHEMA IF NOT EXISTS serving;
CREATE TABLE IF NOT EXISTS serving.index_version (
  version integer PRIMARY KEY, status text NOT NULL CHECK (status IN ('building','candidate','active','retired')),
  model_id text NOT NULL, model_revision text NOT NULL, chunker_version text NOT NULL, masker_profile_version text NOT NULL,
  doc_count integer NOT NULL DEFAULT 0, chunk_count integer NOT NULL DEFAULT 0, eval_summary jsonb,
  created_at timestamp NOT NULL, promoted_at timestamp, retired_at timestamp);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_index ON serving.index_version ((status)) WHERE status = 'active';
CREATE TABLE IF NOT EXISTS serving.kb_chunk (
  chunk_id text NOT NULL, document_id text NOT NULL, article_id integer NOT NULL, article_version integer NOT NULL,
  chunk_no integer NOT NULL, product text NOT NULL, tags text[] NOT NULL DEFAULT '{}', text_masked text NOT NULL,
  token_count integer NOT NULL, embedding vector(384) NOT NULL, fts_vector tsvector NOT NULL, content_hash text NOT NULL,
  visibility_tier text NOT NULL, is_current boolean NOT NULL, index_version integer NOT NULL REFERENCES serving.index_version,
  flags text[] NOT NULL DEFAULT '{}', created_at timestamp NOT NULL, PRIMARY KEY (index_version, chunk_id));
CREATE TABLE IF NOT EXISTS serving.ticket_chunk (
  chunk_id text NOT NULL, document_id text NOT NULL, ticket_id bigint NOT NULL, topic_id text,
  chunk_no integer NOT NULL, product text NOT NULL, tags text[] NOT NULL DEFAULT '{}', text_masked text NOT NULL,
  token_count integer NOT NULL, embedding vector(384) NOT NULL, fts_vector tsvector NOT NULL, content_hash text NOT NULL,
  visibility_tier text NOT NULL, is_current boolean NOT NULL, index_version integer NOT NULL REFERENCES serving.index_version,
  flags text[] NOT NULL DEFAULT '{}', created_at timestamp NOT NULL, PRIMARY KEY (index_version, chunk_id));
CREATE INDEX IF NOT EXISTS kb_chunk_filter ON serving.kb_chunk (index_version, visibility_tier, is_current);
CREATE INDEX IF NOT EXISTS ticket_chunk_filter ON serving.ticket_chunk (index_version, visibility_tier, is_current);
CREATE INDEX IF NOT EXISTS kb_chunk_fts ON serving.kb_chunk USING gin (fts_vector);
CREATE INDEX IF NOT EXISTS ticket_chunk_fts ON serving.ticket_chunk USING gin (fts_vector);
CREATE TABLE IF NOT EXISTS serving.consumer_registry (
  consumer_id text PRIMARY KEY, tiers text[] NOT NULL, rate_limit_per_minute integer NOT NULL, api_key_hash text NOT NULL, owner text NOT NULL);
CREATE TABLE IF NOT EXISTS serving.serving_audit (
  request_id text NOT NULL, consumer_id text NOT NULL, endpoint text NOT NULL, query_hash text NOT NULL, result_chunk_ids text[],
  latency_ms integer NOT NULL, index_version integer NOT NULL, flags_returned text[], created_at timestamp NOT NULL);
CREATE TABLE IF NOT EXISTS serving.lineage (
  run_id text, script text, output_table text, inputs text, row_count bigint, recorded_at timestamp);
CREATE TABLE IF NOT EXISTS serving.purge_log (
  purged_at timestamp NOT NULL, index_version integer, table_name text NOT NULL, ticket_count integer NOT NULL, chunks_deleted integer NOT NULL)
