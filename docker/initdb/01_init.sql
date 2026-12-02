-- Roles and extension for local development (dummy passwords). Databases themselves are created by the scripts.
CREATE ROLE helpdesk_app LOGIN PASSWORD 'helpdesk_dev_pw' CREATEDB;
CREATE ROLE serving_app LOGIN PASSWORD 'serving_dev_pw' CREATEDB;
CREATE EXTENSION IF NOT EXISTS vector;
