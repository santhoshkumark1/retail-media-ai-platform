-- Runs once when the Postgres container initialises (docker-entrypoint-initdb.d).
-- retail_app      : owner, used by ingestion / approvals / logging
-- retail_readonly : SELECT-only, used by every AI / MCP query
CREATE ROLE retail_app LOGIN PASSWORD 'retail_app';
CREATE ROLE retail_readonly LOGIN PASSWORD 'retail_readonly';
CREATE DATABASE retail_media OWNER retail_app;
\connect retail_media
ALTER DEFAULT PRIVILEGES FOR ROLE retail_app IN SCHEMA public GRANT SELECT ON TABLES TO retail_readonly;
GRANT CONNECT ON DATABASE retail_media TO retail_readonly;
GRANT USAGE ON SCHEMA public TO retail_readonly;
ALTER ROLE retail_readonly SET default_transaction_read_only = on;
