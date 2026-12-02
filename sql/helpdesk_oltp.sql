-- Helpdesk OLTP source (blueprint 8.6): normalized and constrained like a real system.
DROP SCHEMA IF EXISTS helpdesk CASCADE;
CREATE SCHEMA helpdesk;
CREATE TABLE helpdesk.customer (
  customer_id bigint PRIMARY KEY, first_name text NOT NULL, last_name text NOT NULL, email_address text, phone text,
  plan_tier text NOT NULL CHECK (plan_tier IN ('free','pro','business')), erased_at timestamp,
  created_at timestamp NOT NULL, updated_at timestamp NOT NULL);
CREATE TABLE helpdesk.agent (
  agent_id bigint PRIMARY KEY, full_name text NOT NULL, username text NOT NULL, email_address text NOT NULL,
  team text NOT NULL CHECK (team IN ('tier1','tier2')), created_at timestamp NOT NULL, updated_at timestamp NOT NULL);
CREATE TABLE helpdesk.ticket (
  ticket_id bigint PRIMARY KEY, customer_id bigint NOT NULL REFERENCES helpdesk.customer, agent_id bigint REFERENCES helpdesk.agent,
  subject text NOT NULL, status text NOT NULL CHECK (status IN ('open','pending','resolved','closed')),
  priority text NOT NULL CHECK (priority IN ('low','normal','high','urgent')), category text NOT NULL, product text NOT NULL,
  app_version text NOT NULL, operating_system text, browser text, error_message text, resolved_at timestamp,
  satisfaction_rating integer, created_at timestamp NOT NULL, updated_at timestamp NOT NULL);
CREATE TABLE helpdesk.ticket_message (
  message_id bigint PRIMARY KEY, ticket_id bigint NOT NULL REFERENCES helpdesk.ticket, author_type text NOT NULL CHECK (author_type IN ('customer','agent')),
  author_id bigint NOT NULL, body text NOT NULL, redacted boolean NOT NULL DEFAULT false,
  created_at timestamp NOT NULL, updated_at timestamp NOT NULL);
CREATE INDEX ticket_updated_idx ON helpdesk.ticket (updated_at, ticket_id);
CREATE INDEX message_updated_idx ON helpdesk.ticket_message (updated_at, message_id);
CREATE INDEX customer_updated_idx ON helpdesk.customer (updated_at, customer_id);
CREATE INDEX agent_updated_idx ON helpdesk.agent (updated_at, agent_id);
CREATE INDEX message_ticket_idx ON helpdesk.ticket_message (ticket_id);
